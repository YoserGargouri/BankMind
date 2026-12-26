"""DTO des routes autres que la recherche."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.ingestion.models import Lang


class ErrorDetail(BaseModel):
    code: str = Field(examples=["validation_error", "qdrant_unavailable", "not_found", "internal_error"])
    message: str
    details: list[dict[str, Any]] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class ChunkOut(BaseModel):
    chunk_id: str
    doc_id: str
    source: str
    title: str
    category: str
    lang: Lang
    article: str
    article_label: str
    page: int
    page_end: int
    part: int
    n_parts: int
    parent_id: str
    date: str | None
    status: str
    access_level: str
    url: str | None
    header: str
    content: str
    siblings: list[str] = Field(
        default_factory=list, description="chunk_id des autres parties du même article"
    )


class HistoryResult(BaseModel):
    rank: int
    chunk_id: str
    doc_id: str
    score_rrf: float | None
    score_rerank: float | None


class HistoryItem(BaseModel):
    search_id: UUID
    session_id: UUID | None
    query: str
    query_lang: Lang
    mode: str
    top_k: int
    filters: dict[str, Any]
    latency_ms: float
    created_at: datetime
    results: list[HistoryResult]


class HistoryPage(BaseModel):
    items: list[HistoryItem]
    total: int


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    qdrant: bool
    database: bool
    models_loaded: bool
    embedding_model: str | None
    reranker_model: str | None
    indexed_points: int | None
    bm25_chunks: int
