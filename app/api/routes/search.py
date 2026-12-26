"""Routes de recherche : réponse JSON et flux SSE ``status → sources → done``."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from sse_starlette import EventSourceResponse

from app.api.deps import AccessDep, DatabaseDep, RetrieverDep
from app.api.errors import to_app_error
from app.core.logging import log_event
from app.ingestion.models import AccessLevel
from app.schemas.api import ErrorResponse
from app.schemas.search import SearchRequest, SearchResponse
from app.services.audit import record_search

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["recherche"])

STATUS_MESSAGES = {
    "fr": {"retrieval": "Recherche hybride…", "rerank": "Reranking…"},
    "ar": {"retrieval": "بحث هجين…", "rerank": "إعادة الترتيب…"},
}
ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorResponse, "description": "Requête invalide"},
    503: {"model": ErrorResponse, "description": "Qdrant ou les modèles indisponibles"},
}


def _restrict(body: SearchRequest, allowed: list[AccessLevel]) -> SearchRequest:
    """Ramène ``filters.access_levels`` à ce que l'appelant a le droit de voir."""
    levels = [x for x in body.filters.access_levels if x in allowed] or ["public"]
    return body.model_copy(update={"filters": body.filters.model_copy(update={"access_levels": levels})})


@router.post("/search", response_model=SearchResponse, responses=ERRORS, summary="Top-k passages (JSON)")
async def search(
    body: SearchRequest, retriever: RetrieverDep, db: DatabaseDep, allowed: AccessDep
) -> SearchResponse:
    body = _restrict(body, allowed)
    start = time.perf_counter()
    try:
        result = await retriever.search(body.query, body.top_k, body.filters, body.mode)
    except Exception as exc:
        raise to_app_error(exc) from exc
    latency = round((time.perf_counter() - start) * 1000, 1)
    search_id = await record_search(db, body, result, latency)
    log_event(
        logger,
        "search",
        lang=result.query_lang,
        mode=body.mode,
        hits=len(result.hits),
        latency_ms=latency,
    )
    return SearchResponse(**result.model_dump(), search_id=search_id, total_latency_ms=latency)


def _event(payload: dict[str, Any]) -> dict[str, str]:
    return {"data": json.dumps(payload, ensure_ascii=False)}


@router.post(
    "/search/stream",
    responses={**ERRORS, 200: {"content": {"text/event-stream": {}}, "description": "Flux SSE"}},
    summary="Recherche en flux SSE : status → sources → done",
)
async def search_stream(
    body: SearchRequest, request: Request, retriever: RetrieverDep, db: DatabaseDep, allowed: AccessDep
) -> EventSourceResponse:
    body = _restrict(body, allowed)

    async def events() -> AsyncIterator[dict[str, str]]:
        start = time.perf_counter()
        from app.ingestion.normalize import detect_lang

        messages = STATUS_MESSAGES[detect_lang(body.query)]
        try:
            yield _event({"type": "status", "step": "retrieval", "message": messages["retrieval"]})
            cands = await retriever.candidates(body.query, body.filters, body.mode)
            if await request.is_disconnected():
                return
            if body.mode == "hybrid_rerank" and retriever.reranker.enabled:
                yield _event({"type": "status", "step": "rerank", "message": messages["rerank"]})
            result = await retriever.rerank(cands, body.top_k)
            if await request.is_disconnected():
                return
            yield _event(
                {
                    "type": "sources",
                    "hits": [h.model_dump() for h in result.hits],
                    "query_lang": result.query_lang,
                }
            )
            latency = round((time.perf_counter() - start) * 1000, 1)
            search_id = await record_search(db, body, result, latency)
            yield _event(
                {
                    "type": "done",
                    "total_latency_ms": latency,
                    "timings_ms": result.timings_ms,
                    "search_id": str(search_id) if search_id else None,
                }
            )
        except Exception as exc:
            error = to_app_error(exc)
            if error.status_code >= 500 and error.code == "internal_error":
                logger.exception("erreur pendant le flux SSE", exc_info=exc)
            yield _event({"type": "error", "code": error.code, "message": error.message})

    return EventSourceResponse(events(), ping=15)
