"""Fixtures partagées. Aucun vrai modèle n'est chargé : encodeur par hachage, Qdrant en mémoire."""

from __future__ import annotations

import warnings
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.core.config import Settings
from app.ingestion.chunk import chunk_document
from app.ingestion.index import ensure_collection, upsert_chunks
from app.ingestion.models import ChunkRecord, DocumentMeta
from app.main import create_app
from app.models.db import Database
from app.services.bm25 import BM25Index
from app.services.embeddings import HashEmbedder
from app.services.reranker import NoReranker
from app.services.retriever import Retriever

warnings.filterwarnings("ignore", message="Payload indexes have no effect")

FIXTURES = Path(__file__).parent / "fixtures"

FR_LIQ = """Tunis, le 10 novembre 2014
CIRCULAIRE AUX BANQUES N°2014-14
Objet : Ratio de liquidité.
Le Gouverneur de la Banque Centrale de Tunisie, Vu la loi n°2016-48,

Article premier : Les banques doivent respecter en permanence un ratio de liquidité qui ne peut être inférieur à 100 %.

Article 2 : Les actifs liquides sont composés des actifs de niveau 1 et des actifs de niveau 2.

Article 3 : La présente circulaire entre en vigueur à compter de sa publication."""

FR_RECL = """CIRCULAIRE AUX BANQUES N°2022-08
Objet : Traitement des réclamations de la clientèle.

Article premier : Le traitement des réclamations de la clientèle est gratuit et confidentiel.

Article 2 : L'établissement délivre un accusé de réception pour toute réclamation reçue."""

AR_COVID = """منشور إلى البنوك عدد 7 لسنة 2020
الموضوع : إجراءات استثنائية لمساندة الأفراد.

الفصل الأول : على البنوك اتخاذ جميع التدابير الضرورية لمساندة الأفراد.

الفصل 2 : على البنوك تأجيل سداد أقساط القروض الممنوحة للأفراد الذين يقل دخلهم الشهري عن ألف دينار."""

FR_INTERNE = """Politique interne de crédit

Article premier : Le taux d'endettement d'un emprunteur ne doit pas dépasser 40 %."""


def meta(doc_id: str, lang: str = "fr", **kw: Any) -> DocumentMeta:
    data: dict[str, Any] = dict(
        doc_id=doc_id,
        title=f"Titre {doc_id}",
        source=f"Source {doc_id}",
        category="circulaire",
        lang=lang,
        date="2020-01-01",
    )
    data.update(kw)
    return DocumentMeta(**data)


def build_sample_chunks() -> list[ChunkRecord]:
    chunks: list[ChunkRecord] = []
    chunks += chunk_document(meta("bct-circ-2014-14-fr", number="2014-14"), [(1, FR_LIQ)])
    chunks += chunk_document(meta("bct-circ-2022-08-fr", number="2022-08"), [(1, FR_RECL)])
    chunks += chunk_document(meta("bct-circ-2020-07-ar", lang="ar", number="2020-07"), [(1, AR_COVID)])
    chunks += chunk_document(
        meta("synth-politique-fr", access_level="interne", category="politique_interne"), [(1, FR_INTERNE)]
    )
    chunks += chunk_document(
        meta("bct-circ-2006-06-fr", status="abroge"),
        [(1, "Article premier : Texte abrogé sur la gouvernance.")],
    )
    return chunks


@pytest.fixture
def sample_chunks() -> list[ChunkRecord]:
    return build_sample_chunks()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        qdrant_url=":memory:",
        embedding_backend="hash",
        embedding_dim=256,
        reranker_backend="none",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        chunks_path=tmp_path / "chunks.jsonl",
        load_models_on_startup=False,
        cors_origins=["http://localhost:3000"],
    )


class FakeReranker:
    """Reranker déterministe : favorise les passages qui contiennent le plus de mots de la question."""

    name = "fake-reranker"
    enabled = True

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        words = set(query.lower().split())
        return [len(words & set(p.lower().split())) / (len(words) or 1) for p in passages]


async def make_retriever(chunks: list[ChunkRecord], reranker: Any = None, dim: int = 256) -> Retriever:
    from qdrant_client import AsyncQdrantClient

    client = AsyncQdrantClient(location=":memory:")
    embedder = HashEmbedder(dim)
    await ensure_collection(client, "test", dim)
    await upsert_chunks(client, "test", chunks, embedder.encode([c.text_to_embed for c in chunks]))
    return Retriever(embedder, client, "test", BM25Index(chunks), reranker or NoReranker(), top_n=10)


@pytest.fixture
async def retriever(sample_chunks: list[ChunkRecord]) -> AsyncIterator[Retriever]:
    r = await make_retriever(sample_chunks, FakeReranker())
    yield r
    await r.client.close()


@pytest.fixture
async def async_client(settings: Settings, retriever: Retriever) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings, retriever=retriever, db=Database(settings.database_url))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


# Mocks demandés par le plan pour tester l'orchestration sans dépendances
@pytest.fixture
def mock_qdrant_client() -> MagicMock:
    client = MagicMock()
    client.query_points = AsyncMock(return_value=MagicMock(points=[]))
    client.retrieve = AsyncMock(return_value=[])
    client.collection_exists = AsyncMock(return_value=True)
    client.count = AsyncMock(return_value=MagicMock(count=0))
    client.close = AsyncMock()
    return client


@pytest.fixture
def mock_bm25(sample_chunks: list[ChunkRecord]) -> BM25Index:
    return BM25Index(sample_chunks)


@pytest.fixture
def mock_cross_encoder() -> FakeReranker:
    return FakeReranker()
