"""DTO Pydantic v2 du moteur et de l'API (contrats B → C et D → C)."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.ingestion.models import AccessLevel, Lang, Status

SearchMode = Literal["bm25", "dense", "hybrid", "hybrid_rerank"]
QueryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lang: Lang | None = Field(default=None, description="Langue des passages ; null = les deux")
    status: Status | None = Field(default="en_vigueur", description="null = en vigueur et abrogés")
    category: str | None = Field(default=None, examples=["circulaire", "loi"])
    doc_id: str | None = None
    access_levels: list[AccessLevel] = Field(
        default_factory=lambda: list[AccessLevel](["public"]), min_length=1
    )


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: QueryText
    top_k: int = Field(default=5, ge=1, le=20)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    session_id: UUID | None = None
    mode: SearchMode = "hybrid_rerank"


class Hit(BaseModel):
    rank: int = Field(ge=1)
    chunk_id: str
    doc_id: str
    source: str
    title: str
    category: str
    article: str
    article_label: str
    page: int
    page_end: int
    lang: Lang
    date: str | None
    status: Status
    url: str | None
    parent_id: str
    content: str
    score_rrf: float | None = None
    score_rerank: float | None = None
    score_dense: float | None = None
    score_bm25: float | None = None


class SearchResult(BaseModel):
    hits: list[Hit]
    query_lang: Lang
    mode: SearchMode
    timings_ms: dict[str, float]


class SearchResponse(SearchResult):
    search_id: UUID | None = None
    total_latency_ms: float
