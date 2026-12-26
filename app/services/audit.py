"""Journal d'audit : chaque recherche et ses résultats sont enregistrés dans PostgreSQL."""

from __future__ import annotations

import logging
import uuid

from app.models.db import Database, SearchQuery, SearchResultRow
from app.schemas.search import SearchRequest, SearchResult

logger = logging.getLogger(__name__)


async def record_search(
    db: Database, request: SearchRequest, result: SearchResult, latency_ms: float
) -> uuid.UUID | None:
    """Enregistre la recherche. Une base indisponible ne doit pas faire échouer la recherche."""
    row = SearchQuery(
        id=uuid.uuid4(),
        session_id=request.session_id,
        query=request.query,
        query_lang=result.query_lang,
        mode=request.mode,
        top_k=request.top_k,
        filters=request.filters.model_dump(),
        latency_ms=latency_ms,
        timings_ms=result.timings_ms,
        results=[
            SearchResultRow(
                rank=h.rank,
                chunk_id=h.chunk_id,
                doc_id=h.doc_id,
                score_rrf=h.score_rrf,
                score_rerank=h.score_rerank,
            )
            for h in result.hits
        ],
    )
    try:
        async with db.sessions() as session:
            session.add(row)
            await session.commit()
        return row.id
    except Exception:
        logger.warning("journal d'audit indisponible : recherche non enregistrée", exc_info=True)
        return None
