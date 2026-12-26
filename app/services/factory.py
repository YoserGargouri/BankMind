"""Construction des composants du moteur à partir de la configuration."""

from __future__ import annotations

from qdrant_client import AsyncQdrantClient

from app.core.config import Settings
from app.services.bm25 import BM25Index
from app.services.embeddings import build_embedder
from app.services.reranker import build_reranker
from app.services.retriever import Retriever


def build_qdrant(settings: Settings) -> AsyncQdrantClient:
    if settings.qdrant_url == ":memory:":
        return AsyncQdrantClient(location=":memory:")
    return AsyncQdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key,
        timeout=30,
        check_compatibility=False,
    )


def build_retriever(settings: Settings, client: AsyncQdrantClient | None = None) -> Retriever:
    """Charge bge-m3, le reranker et l'index BM25 (une seule fois, au démarrage de l'API)."""
    return Retriever(
        embedder=build_embedder(settings),
        client=client or build_qdrant(settings),
        collection=settings.qdrant_collection,
        bm25=BM25Index.from_jsonl(settings.chunks_path),
        reranker=build_reranker(settings),
        top_n=settings.retrieval_top_n,
        rrf_k=settings.rrf_k,
    )
