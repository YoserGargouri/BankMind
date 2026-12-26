"""Santé du service : utilisée par les healthchecks Docker et Kubernetes."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app import __version__
from app.api.deps import DatabaseDep
from app.schemas.api import HealthOut
from app.services.retriever import Retriever

router = APIRouter(tags=["santé"])


@router.get("/health", response_model=HealthOut)
async def health(request: Request, response: Response, db: DatabaseDep) -> HealthOut:
    retriever: Retriever | None = getattr(request.app.state, "retriever", None)
    qdrant_ok = False
    points: int | None = None
    if retriever is not None:
        try:
            if await retriever.client.collection_exists(retriever.collection):
                points = int((await retriever.client.count(retriever.collection, exact=False)).count)
            qdrant_ok = True
        except Exception:
            qdrant_ok = False
    db_ok = await db.ping()
    ok = retriever is not None and qdrant_ok and db_ok
    if not ok:
        response.status_code = 503
    return HealthOut(
        status="ok" if ok else "degraded",
        version=__version__,
        qdrant=qdrant_ok,
        database=db_ok,
        models_loaded=retriever is not None,
        embedding_model=retriever.embedder.name if retriever else None,
        reranker_model=retriever.reranker.name if retriever else None,
        indexed_points=points,
        bm25_chunks=len(retriever.bm25) if retriever else 0,
    )
