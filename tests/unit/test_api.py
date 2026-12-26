from __future__ import annotations

import json
import uuid
from pathlib import Path

import httpx
import pytest

from app.core.config import ROOT_DIR, Settings
from app.main import create_app
from app.models.db import Database
from app.services.retriever import Retriever


def sse_events(text: str) -> list[dict[str, object]]:
    return [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]


async def test_search_returns_hits_and_logs_history(async_client: httpx.AsyncClient) -> None:
    session = str(uuid.uuid4())
    resp = await async_client.post(
        "/api/v1/search",
        json={"query": "Quel est le ratio de liquidité ?", "top_k": 2, "session_id": session},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["query_lang"] == "fr" and len(body["hits"]) == 2
    hit = body["hits"][0]
    assert {
        "chunk_id",
        "doc_id",
        "source",
        "article",
        "page",
        "lang",
        "date",
        "content",
        "score_rrf",
        "score_rerank",
        "rank",
    } <= hit.keys()
    assert body["search_id"] and body["total_latency_ms"] >= 0
    assert resp.headers["x-request-id"]

    hist = (await async_client.get("/api/v1/history", params={"session_id": session})).json()
    assert hist["total"] == 1
    item = hist["items"][0]
    assert item["query"] == "Quel est le ratio de liquidité ?"
    assert [r["rank"] for r in item["results"]] == [1, 2]
    other = (await async_client.get("/api/v1/history", params={"session_id": str(uuid.uuid4())})).json()
    assert other["total"] == 0


@pytest.mark.parametrize(
    "payload",
    [
        {"query": ""},
        {"query": "   "},
        {"query": "ab"},
        {"query": "x" * 501},
        {"query": "ratio", "top_k": 0},
        {"query": "ratio", "top_k": 21},
        {"query": "ratio", "session_id": "pas-un-uuid"},
        {"query": "ratio", "filters": {"lang": "en"}},
        {"query": "ratio", "filters": {"inconnu": 1}},
        {"query": "ratio", "mode": "llm"},
    ],
)
async def test_validation_errors_are_422_with_uniform_body(
    async_client: httpx.AsyncClient, payload: dict[str, object]
) -> None:
    resp = await async_client.post("/api/v1/search", json=payload)
    assert resp.status_code == 422
    error = resp.json()["error"]
    assert error["code"] == "validation_error" and error["details"]


async def test_stream_event_order(async_client: httpx.AsyncClient) -> None:
    resp = await async_client.post(
        "/api/v1/search/stream", json={"query": "accusé de réception des réclamations", "top_k": 2}
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = sse_events(resp.text)
    assert [e["type"] for e in events] == ["status", "status", "sources", "done"]
    assert [e.get("step") for e in events[:2]] == ["retrieval", "rerank"]
    assert events[2]["query_lang"] == "fr" and len(events[2]["hits"]) == 2  # type: ignore[arg-type]
    assert "total_latency_ms" in events[3]


async def test_stream_in_arabic_without_rerank_step(async_client: httpx.AsyncClient) -> None:
    resp = await async_client.post(
        "/api/v1/search/stream", json={"query": "تأجيل سداد أقساط القروض", "mode": "hybrid"}
    )
    events = sse_events(resp.text)
    assert [e["type"] for e in events] == ["status", "sources", "done"]
    assert events[0]["message"] == "بحث هجين…"


async def test_stream_reports_qdrant_failure(
    async_client: httpx.AsyncClient, retriever: Retriever, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(*_: object, **__: object) -> None:
        raise httpx.ConnectError("refusé")

    monkeypatch.setattr(retriever.client, "query_points", down)
    events = sse_events(
        (await async_client.post("/api/v1/search/stream", json={"query": "ratio de liquidité"})).text
    )
    assert events[-1] == {
        "type": "error",
        "code": "qdrant_unavailable",
        "message": "La base vectorielle Qdrant ne répond pas.",
    }
    resp = await async_client.post("/api/v1/search", json={"query": "ratio de liquidité"})
    assert resp.status_code == 503 and resp.json()["error"]["code"] == "qdrant_unavailable"


async def test_unexpected_error_is_500(
    async_client: httpx.AsyncClient, retriever: Retriever, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def bug(*_: object, **__: object) -> None:
        raise KeyError("bug")

    monkeypatch.setattr(retriever, "candidates", bug)
    resp = await async_client.post("/api/v1/search", json={"query": "ratio de liquidité"})
    assert resp.status_code == 500 and resp.json()["error"]["code"] == "internal_error"
    events = sse_events(
        (await async_client.post("/api/v1/search/stream", json={"query": "ratio de liquidité"})).text
    )
    assert events[-1]["code"] == "internal_error"


async def test_get_chunk(async_client: httpx.AsyncClient, retriever: Retriever) -> None:
    chunk = next(iter(retriever.bm25.store.values()))
    resp = await async_client.get(f"/api/v1/chunks/{chunk.chunk_id}")
    assert resp.status_code == 200
    assert resp.json()["content"] == chunk.content and "content_search" not in resp.json()
    missing = await async_client.get("/api/v1/chunks/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"
    malformed = await async_client.get("/api/v1/chunks/pas-un-uuid")
    assert malformed.status_code == 404


async def test_health_and_unknown_route(async_client: httpx.AsyncClient) -> None:
    resp = await async_client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok" and body["models_loaded"] and body["indexed_points"] > 0
    assert (await async_client.get("/nope")).json()["error"]["code"] == "not_found"


async def test_api_without_models_and_with_broken_db(settings: Settings, tmp_path: Path) -> None:
    broken = Database(f"sqlite+aiosqlite:///{tmp_path}/missing-dir/x.db")
    app = create_app(settings, retriever=None, db=broken)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client,
    ):
        resp = await client.post("/api/v1/search", json={"query": "ratio de liquidité"})
        assert resp.status_code == 503 and resp.json()["error"]["code"] == "models_not_loaded"
        health = await client.get("/health")
        assert health.status_code == 503 and health.json()["status"] == "degraded"
        assert health.json()["database"] is False


async def test_search_still_works_when_audit_db_fails(
    settings: Settings, retriever: Retriever, tmp_path: Path
) -> None:
    broken = Database(f"sqlite+aiosqlite:///{tmp_path}/missing-dir/x.db")
    app = create_app(settings, retriever=retriever, db=broken)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client,
    ):
        resp = await client.post("/api/v1/search", json={"query": "ratio de liquidité"})
        assert resp.status_code == 200 and resp.json()["search_id"] is None


async def test_lifespan_builds_retriever_from_settings(
    settings: Settings, sample_chunks: list[object]
) -> None:
    from app.ingestion.pipeline import write_chunks

    write_chunks(sample_chunks, settings.chunks_path)  # type: ignore[arg-type]
    app = create_app(settings.model_copy(update={"load_models_on_startup": True}))
    async with app.router.lifespan_context(app):
        assert app.state.retriever is not None and len(app.state.retriever.bm25) == len(sample_chunks)


@pytest.mark.parametrize("raw", ["http://a.test,http://b.test", '["http://a.test", "http://b.test"]'])
def test_cors_origins_from_env(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("CORS_ORIGINS", raw)
    assert Settings(_env_file=None).cors_origins == ["http://a.test", "http://b.test"]


def test_relative_paths_resolve_from_project_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHUNKS_PATH", "data/processed/chunks.jsonl")
    assert Settings(_env_file=None).chunks_path == ROOT_DIR / "data" / "processed" / "chunks.jsonl"


def _internal_ids(retriever: Retriever) -> set[str]:
    return {c.chunk_id for c in retriever.bm25.store.values() if c.access_level == "interne"}


ASK_INTERNAL = {
    "query": "taux d'endettement d'un emprunteur",
    "top_k": 20,
    "filters": {"access_levels": ["interne"]},
}


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "mauvaise"}])
@pytest.mark.parametrize("configured", [None, "cle-secrete"])
async def test_internal_documents_stay_hidden(
    settings: Settings, retriever: Retriever, headers: dict[str, str], configured: str | None
) -> None:
    app = create_app(
        settings.model_copy(update={"internal_api_key": configured}),
        retriever=retriever,
        db=Database(settings.database_url),
    )
    internal = _internal_ids(retriever)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t", headers=headers
        ) as client,
    ):
        hits = (await client.post("/api/v1/search", json=ASK_INTERNAL)).json()["hits"]
        assert hits and not internal & {h["chunk_id"] for h in hits}
        events = sse_events((await client.post("/api/v1/search/stream", json=ASK_INTERNAL)).text)
        sources = next(e for e in events if e["type"] == "sources")
        assert not internal & {h["chunk_id"] for h in sources["hits"]}  # type: ignore[attr-defined]
        for chunk_id in internal:
            resp = await client.get(f"/api/v1/chunks/{chunk_id}")
            assert resp.status_code == 404 and resp.json()["error"]["code"] == "not_found"


async def test_internal_documents_with_valid_key(settings: Settings, retriever: Retriever) -> None:
    app = create_app(
        settings.model_copy(update={"internal_api_key": "cle-secrete"}),
        retriever=retriever,
        db=Database(settings.database_url),
    )
    internal = _internal_ids(retriever)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t", headers={"X-API-Key": "cle-secrete"}
        ) as client,
    ):
        hits = (await client.post("/api/v1/search", json=ASK_INTERNAL)).json()["hits"]
        assert {h["chunk_id"] for h in hits} == internal
        for chunk_id in internal:
            assert (await client.get(f"/api/v1/chunks/{chunk_id}")).status_code == 200


async def test_history_requires_session_id(async_client: httpx.AsyncClient) -> None:
    resp = await async_client.get("/api/v1/history")
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "validation_error"
