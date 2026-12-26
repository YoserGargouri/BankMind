"""Texte complet d'un chunk, pour le SourceDrawer de l'interface."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import AccessDep, RetrieverDep
from app.api.errors import AppError, to_app_error
from app.schemas.api import ChunkOut, ErrorResponse

router = APIRouter(prefix="/api/v1", tags=["chunks"])


@router.get("/chunks/{chunk_id}", response_model=ChunkOut, responses={404: {"model": ErrorResponse}})
async def get_chunk(chunk_id: str, retriever: RetrieverDep, allowed: AccessDep) -> ChunkOut:
    try:
        chunk = await retriever.get_chunk(chunk_id)
    except Exception as exc:
        # un identifiant mal formé est refusé par Qdrant : c'est un « introuvable »
        error = to_app_error(exc)
        if error.code == "internal_error":
            chunk = None
        else:
            raise error from exc
    # même réponse qu'un identifiant inconnu : on ne révèle pas l'existence du document
    if chunk is None or chunk.access_level not in allowed:
        raise AppError(404, "not_found", f"Chunk {chunk_id} introuvable.")
    siblings = (
        [
            c.chunk_id
            for c in sorted(retriever.bm25.store.values(), key=lambda c: c.part)
            if c.parent_id == chunk.parent_id and c.chunk_id != chunk.chunk_id
        ]
        if chunk.n_parts > 1
        else []
    )
    return ChunkOut(**chunk.model_dump(exclude={"content_search", "chunk_index"}), siblings=siblings)
