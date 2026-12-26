from __future__ import annotations

import sys
import types
from typing import Any
from unittest.mock import MagicMock

import pytest
from qdrant_client import AsyncQdrantClient

from app.core.config import Settings
from app.ingestion.index import count_points, delete_stale, ensure_collection, upsert_chunks
from app.ingestion.models import ChunkRecord
from app.schemas.search import SearchFilters
from app.services.bm25 import BM25Index, bm25_allows, light_stem_ar, query_languages, tokenize
from app.services.embeddings import HashEmbedder, build_embedder
from app.services.references import match_reference, parse_reference
from app.services.reranker import NoReranker, build_reranker, sigmoid
from app.services.retriever import Retriever, qdrant_filter, rrf_fuse
from tests.conftest import FakeReranker, make_retriever

ALL = SearchFilters(status=None, access_levels=["public", "interne"])

# --- fusion RRF -----------------------------------------------------------------------


def test_rrf_formula_on_fixed_lists() -> None:
    fused = rrf_fuse([["a", "b", "c"], ["b", "d"]], k=60)
    assert fused["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["d"] == pytest.approx(1 / 62)
    assert list(fused) == ["b", "a", "d", "c"]


def test_rrf_weights() -> None:
    fused = rrf_fuse([["a"], ["b"]], k=60, weights=[1.0, 3.0])
    assert list(fused) == ["b", "a"]
    assert rrf_fuse([], k=60) == {}


# --- BM25 -----------------------------------------------------------------------------


def test_tokenize_french_and_references() -> None:
    tokens = tokenize("Les ratios de liquidité de la loi 2016-48", "fr")
    assert "2016-48" in tokens and "2016" in tokens and "48" in tokens
    assert "les" not in tokens and "de" not in tokens
    assert tokenize("banque", "fr") == tokenize("banques", "fr")  # racinisation Snowball


def test_tokenize_arabic_light_stemming() -> None:
    assert light_stem_ar("والمؤسسات") == "مؤسس"
    assert light_stem_ar("بنك") == "بنك"
    assert "قروض" in tokenize("القروض", "ar")
    assert "في" not in tokenize("في البنوك", "ar")


def test_bm25_search_and_filters(sample_chunks: list[ChunkRecord]) -> None:
    idx = BM25Index(sample_chunks)
    assert len(idx) == len(sample_chunks) and idx.size("ar") > 0
    top = idx.search("ratio de liquidité", "fr", 3)
    assert idx.get(top[0][0]).doc_id == "bct-circ-2014-14-fr"  # type: ignore[union-attr]
    ar = idx.search("تأجيل سداد أقساط القروض", "ar", 3)
    assert idx.get(ar[0][0]).article == "2"  # type: ignore[union-attr]
    # document interne invisible par défaut, visible avec le bon niveau d'accès
    assert all(
        idx.get(c).access_level == "public"
        for c, _ in idx.search("taux d'endettement", "fr", 5, SearchFilters())
    )  # type: ignore[union-attr]
    assert idx.search("taux d'endettement", "fr", 5, ALL)
    # texte abrogé exclu par défaut
    assert not idx.search("gouvernance abrogé", "fr", 5, SearchFilters())
    assert idx.search("gouvernance abrogé", "fr", 5, ALL)
    assert idx.search("", "fr", 5) == []
    assert BM25Index([]).search("ratio", "fr") == []
    assert idx.get("absent") is None


def test_bm25_allows_and_query_languages(sample_chunks: list[ChunkRecord]) -> None:
    ar_chunk = next(c for c in sample_chunks if c.lang == "ar")
    assert bm25_allows(ar_chunk, None)
    assert not bm25_allows(ar_chunk, SearchFilters(lang="fr"))
    assert query_languages("fr", SearchFilters(lang="ar")) == ("ar",)
    assert query_languages("fr", None) == ("fr",)


def test_bm25_from_jsonl(tmp_path: Any, sample_chunks: list[ChunkRecord]) -> None:
    from app.ingestion.pipeline import write_chunks

    path = tmp_path / "c.jsonl"
    write_chunks(sample_chunks, path)
    assert len(BM25Index.from_jsonl(path)) == len(sample_chunks)
    assert len(BM25Index.from_jsonl(tmp_path / "absent.jsonl")) == 0


# --- références -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "article", "number"),
    [
        ("article 2 de la loi 2016-48", "2", "2016-48"),
        ("Article premier de la circulaire 2014-14", "1", "2014-14"),
        ("art. 10 bis circulaire 91-24", "10bis", "91-24"),
        ("الفصل 3 من المنشور عدد 7 لسنة 2020", "3", "2020-07"),
        ("الفصل الثاني", "2", None),
    ],
)
def test_parse_reference(query: str, article: str, number: str | None) -> None:
    ref = parse_reference(query)
    assert ref is not None and ref.article == article and ref.number == number


def test_match_reference(sample_chunks: list[ChunkRecord]) -> None:
    assert parse_reference("ratio de liquidité") is None
    ref = parse_reference("article 2 de la circulaire 2014-14")
    assert ref is not None
    found = match_reference(ref, sample_chunks)
    assert [(c.doc_id, c.article) for c in found] == [("bct-circ-2014-14-fr", "2")]
    no_number = parse_reference("article 2")
    assert no_number is not None and match_reference(no_number, sample_chunks) == []


# --- encodeurs et reranker ------------------------------------------------------------


def test_hash_embedder_is_normalized_and_deterministic() -> None:
    emb = HashEmbedder(64)
    a, b = emb.encode(["ratio de liquidité", "ratio de liquidité"])
    assert a == b and sum(x * x for x in a) == pytest.approx(1.0)
    assert emb.encode([""])[0] == [0.0] * 64


def test_hf_wrappers_with_fake_sentence_transformers(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = types.ModuleType("sentence_transformers")

    class FakeST:
        def __init__(self, name: str, device: str) -> None:
            self.name = name

        def get_sentence_embedding_dimension(self) -> int:
            return 3

        def encode(self, texts: list[str], **kw: Any) -> list[list[float]]:
            assert kw["normalize_embeddings"] is True
            return [[1.0, 0.0, 0.0] for _ in texts]

    class FakeCE:
        def __init__(self, name: str, max_length: int, device: str) -> None:
            pass

        def predict(self, pairs: list[tuple[str, str]], **kw: Any) -> list[float]:
            return [0.0 if "non" in p else 2.0 for _, p in pairs]

    fake.SentenceTransformer = FakeST  # type: ignore[attr-defined]
    fake.CrossEncoder = FakeCE  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake)

    emb = build_embedder(Settings(embedding_backend="bge-m3"))
    assert emb.dim == 3 and emb.encode(["x"]) == [[1.0, 0.0, 0.0]]
    rr = build_reranker(Settings(reranker_backend="bge"))
    assert rr.enabled and rr.score("q", ["oui", "non"]) == [pytest.approx(sigmoid(2.0)), 0.5]
    assert rr.score("q", []) == []
    assert build_embedder(Settings(embedding_backend="hash", embedding_dim=8)).dim == 8
    assert isinstance(build_reranker(Settings(reranker_backend="none")), NoReranker)


# --- Qdrant ---------------------------------------------------------------------------


async def test_index_lifecycle(sample_chunks: list[ChunkRecord]) -> None:
    client = AsyncQdrantClient(location=":memory:")
    emb = HashEmbedder(32)
    assert await ensure_collection(client, "c", 32) is True
    assert await ensure_collection(client, "c", 32) is False
    vectors = emb.encode([c.text_to_embed for c in sample_chunks])
    assert await upsert_chunks(client, "c", sample_chunks, vectors, batch_size=4) == len(sample_chunks)
    assert await count_points(client, "c") == len(sample_chunks)
    # ré-ingestion du même texte avec un chunk de moins : l'ancien point est supprimé
    doc = sample_chunks[0].doc_id
    keep = {c.chunk_id for c in sample_chunks if c.doc_id != doc or c.article != "3"}
    removed = await delete_stale(client, "c", {doc}, keep)
    assert removed == 1 and await count_points(client, "c") == len(sample_chunks) - 1
    with pytest.raises(ValueError, match="taille"):
        await ensure_collection(client, "c", 64)
    assert await ensure_collection(client, "c", 64, recreate=True) is True
    with pytest.raises(ValueError):
        await upsert_chunks(client, "c", sample_chunks, vectors[:1])
    await client.close()


def test_qdrant_filter() -> None:
    flt = qdrant_filter(SearchFilters(lang="ar", category="loi", doc_id="d"))
    assert flt is not None and flt.must is not None
    keys = [c.key for c in flt.must]  # type: ignore[union-attr]
    assert keys == ["lang", "status", "category", "doc_id", "access_level"]


# --- moteur complet -------------------------------------------------------------------


async def test_search_modes(retriever: Retriever) -> None:
    for mode in ("bm25", "dense", "hybrid", "hybrid_rerank"):
        result = await retriever.search("Quel est le ratio de liquidité minimum ?", 3, ALL, mode)  # type: ignore[arg-type]
        assert result.hits[0].doc_id == "bct-circ-2014-14-fr", mode
        assert result.query_lang == "fr"
        assert [h.rank for h in result.hits] == list(range(1, len(result.hits) + 1))
    assert "rerank" in result.timings_ms and result.hits[0].score_rerank is not None
    dense_only = await retriever.search("ratio de liquidité", 3, ALL, "dense")
    assert "bm25" not in dense_only.timings_ms and dense_only.hits[0].score_bm25 is None


async def test_search_arabic_reference_and_filters(retriever: Retriever) -> None:
    ar = await retriever.search("تأجيل سداد أقساط القروض", 2, ALL, "hybrid")
    assert ar.query_lang == "ar" and ar.hits[0].lang == "ar"
    ref = await retriever.search("article 3 de la circulaire 2014-14", 1, ALL, "hybrid")
    assert (ref.hits[0].doc_id, ref.hits[0].article) == ("bct-circ-2014-14-fr", "3")
    only_ar = await retriever.search("ratio de liquidité", 5, SearchFilters(lang="ar", status=None), "hybrid")
    assert all(h.lang == "ar" for h in only_ar.hits)
    public = await retriever.search("taux d'endettement 40 %", 5, SearchFilters(), "hybrid")
    assert all(h.doc_id != "synth-politique-fr" for h in public.hits)


async def test_rerank_reorders_candidates(sample_chunks: list[ChunkRecord]) -> None:
    r = await make_retriever(sample_chunks, FakeReranker())
    cands = await r.candidates("accusé de réception réclamation", ALL, "hybrid_rerank")
    result = await r.rerank(cands, 2)
    assert result.hits[0].doc_id == "bct-circ-2022-08-fr"
    scores = [h.score_rerank for h in result.hits]
    assert scores == sorted(scores, reverse=True)  # type: ignore[type-var]
    await r.client.close()


async def test_get_chunk_from_store_and_qdrant(
    retriever: Retriever, sample_chunks: list[ChunkRecord]
) -> None:
    target = sample_chunks[1]
    assert (await retriever.get_chunk(target.chunk_id)) == target
    retriever.bm25 = BM25Index([])  # magasin vide : lecture du payload Qdrant
    from_qdrant = await retriever.get_chunk(target.chunk_id)
    assert from_qdrant is not None and from_qdrant.content == target.content
    assert await retriever.get_chunk("00000000-0000-0000-0000-000000000000") is None
    dense = await retriever.search("ratio de liquidité", 2, ALL, "dense")  # payloads relus depuis Qdrant
    assert dense.hits


async def test_retriever_with_mocks(
    mock_qdrant_client: MagicMock, mock_bm25: BM25Index, mock_cross_encoder: FakeReranker
) -> None:
    r = Retriever(HashEmbedder(16), mock_qdrant_client, "c", mock_bm25, mock_cross_encoder)
    result = await r.search("ratio de liquidité", 2, ALL)
    mock_qdrant_client.query_points.assert_awaited_once()
    assert result.hits[0].score_dense is None and result.hits[0].score_bm25 is not None
