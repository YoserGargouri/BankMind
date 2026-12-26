"""Historique des recherches (journal d'audit PostgreSQL)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import SessionDep
from app.models.db import SearchQuery
from app.schemas.api import HistoryItem, HistoryPage, HistoryResult

router = APIRouter(prefix="/api/v1", tags=["historique"])


@router.get("/history", response_model=HistoryPage)
async def history(
    session: SessionDep,
    session_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> HistoryPage:
    base = select(SearchQuery).where(SearchQuery.session_id == session_id)
    total = await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = (
        await session.scalars(
            base.options(selectinload(SearchQuery.results))
            .order_by(SearchQuery.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    items = [
        HistoryItem(
            search_id=r.id,
            session_id=r.session_id,
            query=r.query,
            query_lang=r.query_lang,
            mode=r.mode,
            top_k=r.top_k,
            filters=r.filters,
            latency_ms=r.latency_ms,
            created_at=r.created_at,
            results=[
                HistoryResult(
                    rank=x.rank,
                    chunk_id=x.chunk_id,
                    doc_id=x.doc_id,
                    score_rrf=x.score_rrf,
                    score_rerank=x.score_rerank,
                )
                for x in r.results
            ],
        )
        for r in rows
    ]
    return HistoryPage(items=items, total=total)
