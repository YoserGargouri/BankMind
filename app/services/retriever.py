"""Moteur de recherche hybride : dense (bge-m3 + Qdrant) ‖ BM25 → fusion RRF → reranker.

La recherche se fait en deux temps, pour que la route SSE puisse annoncer chaque étape :
``candidates()`` (dense + BM25 + RRF) puis ``rerank()``. ``search()`` enchaîne les deux.
Les calculs de modèles tournent dans ``asyncio.to_thread`` : la boucle d'événements de
FastAPI n'est jamais bloquée.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from qdrant_client import AsyncQdrantClient, models

from app.ingestion.models import ChunkRecord, Lang
from app.ingestion.normalize import detect_lang
from app.schemas.search import Hit, SearchFilters, SearchMode, SearchResult
from app.services.bm25 import BM25Index, bm25_allows, query_languages
from app.services.embeddings import Embedder
from app.services.references import match_reference, parse_reference
from app.services.reranker import Reranker


def rrf_fuse(
    rankings: Sequence[Sequence[str]], k: int = 60, weights: Sequence[float] | None = None
) -> dict[str, float]:
    """Reciprocal Rank Fusion : score(d) = Σ wᵢ / (k + rangᵢ(d)), rang à partir de 1."""
    weights = weights or [1.0] * len(rankings)
    scores: dict[str, float] = {}
    for ranking, weight in zip(rankings, weights, strict=True):
        for rank, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + weight / (k + rank)
    return dict(sorted(scores.items(), key=lambda kv: kv[1], reverse=True))


def qdrant_filter(flt: SearchFilters) -> models.Filter | None:
    must: list[models.Condition] = []
    if flt.lang is not None:
        must.append(models.FieldCondition(key="lang", match=models.MatchValue(value=flt.lang)))
    if flt.status is not None:
        must.append(models.FieldCondition(key="status", match=models.MatchValue(value=flt.status)))
    if flt.category is not None:
        must.append(models.FieldCondition(key="category", match=models.MatchValue(value=flt.category)))
    if flt.doc_id is not None:
        must.append(models.FieldCondition(key="doc_id", match=models.MatchValue(value=flt.doc_id)))
    must.append(models.FieldCondition(key="access_level", match=models.MatchAny(any=list(flt.access_levels))))
    return models.Filter(must=must) if must else None


@dataclass
class Candidate:
    chunk: ChunkRecord
    score_rrf: float
    score_dense: float | None = None
    score_bm25: float | None = None


@dataclass
class CandidateSet:
    query: str
    query_lang: Lang
    mode: SearchMode
    items: list[Candidate]
    timings_ms: dict[str, float] = field(default_factory=dict)


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


class Retriever:
    def __init__(
        self,
        embedder: Embedder,
        client: AsyncQdrantClient,
        collection: str,
        bm25: BM25Index,
        reranker: Reranker,
        top_n: int = 20,
        rrf_k: int = 60,
    ) -> None:
        self.embedder = embedder
        self.client = client
        self.collection = collection
        self.bm25 = bm25
        self.reranker = reranker
        self.top_n = top_n
        self.rrf_k = rrf_k

    async def _dense(
        self, query: str, flt: SearchFilters, timings: dict[str, float]
    ) -> list[tuple[ChunkRecord, float]]:
        start = time.perf_counter()
        vector = (await asyncio.to_thread(self.embedder.encode, [query]))[0]
        timings["embed"] = _ms(start)
        start = time.perf_counter()
        response = await self.client.query_points(
            self.collection,
            query=vector,
            query_filter=qdrant_filter(flt),
            limit=self.top_n,
            with_payload=True,
        )
        timings["dense"] = _ms(start)
        hits: list[tuple[ChunkRecord, float]] = []
        for point in response.points:
            payload: dict[str, Any] = dict(point.payload or {})
            chunk = self.bm25.get(str(point.id))
            if chunk is None:
                payload.setdefault("content_search", payload.get("content", ""))
                chunk = ChunkRecord.model_validate(payload)
            hits.append((chunk, float(point.score)))
        return hits

    async def _lexical(
        self, query: str, lang: Lang, flt: SearchFilters, timings: dict[str, float]
    ) -> list[tuple[ChunkRecord, float]]:
        start = time.perf_counter()
        results: list[tuple[str, float]] = []
        for search_lang in query_languages(lang, flt):
            results += await asyncio.to_thread(self.bm25.search, query, search_lang, self.top_n, flt)
        results.sort(key=lambda r: r[1], reverse=True)
        timings["bm25"] = _ms(start)
        out: list[tuple[ChunkRecord, float]] = []
        for chunk_id, score in results[: self.top_n]:
            chunk = self.bm25.get(chunk_id)
            if chunk is not None:
                out.append((chunk, score))
        return out

    def _references(self, query: str, flt: SearchFilters) -> list[ChunkRecord]:
        """« article 2 de la loi 2016-48 » : le chunk visé forme une 3ᵉ liste pour la fusion."""
        ref = parse_reference(query)
        if ref is None:
            return []
        return [c for c in match_reference(ref, self.bm25.store.values()) if bm25_allows(c, flt)][:3]

    async def candidates(
        self, query: str, filters: SearchFilters | None = None, mode: SearchMode = "hybrid_rerank"
    ) -> CandidateSet:
        flt = filters or SearchFilters()
        lang = detect_lang(query)
        timings: dict[str, float] = {}

        async def none() -> list[tuple[ChunkRecord, float]]:
            return []

        use_dense = mode != "bm25"
        use_bm25 = mode != "dense"
        dense, lexical = await asyncio.gather(
            self._dense(query, flt, timings) if use_dense else none(),
            self._lexical(query, lang, flt, timings) if use_bm25 else none(),
        )

        start = time.perf_counter()
        refs = self._references(query, flt) if use_bm25 else []
        rankings = [
            [c.chunk_id for c, _ in dense],
            [c.chunk_id for c, _ in lexical],
            [c.chunk_id for c in refs],
        ]
        # une référence explicite pèse 3 listes : elle passe devant tout le reste
        fused = rrf_fuse(rankings, k=self.rrf_k, weights=[1.0, 1.0, 3.0])
        by_id = {c.chunk_id: c for c in [*(c for c, _ in dense), *(c for c, _ in lexical), *refs]}
        dense_scores = {c.chunk_id: s for c, s in dense}
        bm25_scores = {c.chunk_id: s for c, s in lexical}
        items = [
            Candidate(by_id[cid], score, dense_scores.get(cid), bm25_scores.get(cid))
            for cid, score in list(fused.items())[: self.top_n]
        ]
        timings["fusion"] = _ms(start)
        return CandidateSet(query, lang, mode, items, timings)

    async def rerank(self, cands: CandidateSet, top_k: int = 5) -> SearchResult:
        timings = dict(cands.timings_ms)
        items = cands.items
        rerank_scores: list[float | None] = [None] * len(items)
        if cands.mode == "hybrid_rerank" and self.reranker.enabled and items:
            start = time.perf_counter()
            passages = [c.chunk.text_to_embed for c in items]
            scores = await asyncio.to_thread(self.reranker.score, cands.query, passages)
            timings["rerank"] = _ms(start)
            order = sorted(range(len(items)), key=lambda i: scores[i], reverse=True)
            items = [items[i] for i in order]
            rerank_scores = [scores[i] for i in order]
        hits = [_to_hit(c, rank, rerank_scores[rank - 1]) for rank, c in enumerate(items[:top_k], start=1)]
        return SearchResult(hits=hits, query_lang=cands.query_lang, mode=cands.mode, timings_ms=timings)

    async def search(
        self,
        query: str,
        top_k: int = 5,
        filters: SearchFilters | None = None,
        mode: SearchMode = "hybrid_rerank",
    ) -> SearchResult:
        return await self.rerank(await self.candidates(query, filters, mode), top_k)

    async def get_chunk(self, chunk_id: str) -> ChunkRecord | None:
        chunk = self.bm25.get(chunk_id)
        if chunk is not None:
            return chunk
        points = await self.client.retrieve(self.collection, ids=[chunk_id], with_payload=True)
        if not points:
            return None
        payload: dict[str, Any] = dict(points[0].payload or {})
        payload.setdefault("content_search", payload.get("content", ""))
        return ChunkRecord.model_validate(payload)


def _to_hit(c: Candidate, rank: int, score_rerank: float | None) -> Hit:
    ch = c.chunk
    return Hit(
        rank=rank,
        chunk_id=ch.chunk_id,
        doc_id=ch.doc_id,
        source=ch.source,
        title=ch.title,
        category=ch.category,
        article=ch.article,
        article_label=ch.article_label,
        page=ch.page,
        page_end=ch.page_end,
        lang=ch.lang,
        date=ch.date,
        status=ch.status,
        url=ch.url,
        parent_id=ch.parent_id,
        content=ch.content,
        score_rrf=round(c.score_rrf, 6),
        score_rerank=None if score_rerank is None else round(score_rerank, 6),
        score_dense=None if c.score_dense is None else round(c.score_dense, 6),
        score_bm25=None if c.score_bm25 is None else round(c.score_bm25, 4),
    )
