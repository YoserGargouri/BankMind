from __future__ import annotations

import logging
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.logging import JsonFormatter, log_event, setup_logging
from app.ingestion.models import ChunkRecord
from app.services.evaluation import (
    GoldenItem,
    RelevantRef,
    evaluate_mode,
    hit_at,
    load_golden,
    metrics_for,
    mrr_at,
    ndcg_at,
    percentile,
    recall_at,
    render_fiche,
    resolve_golden,
    save_golden,
)
from app.services.retriever import Retriever


def test_metrics_on_known_lists() -> None:
    ranked, relevant = ["a", "x", "b", "y"], {"a", "b"}
    assert recall_at(ranked, relevant, 1) == 0.5
    assert recall_at(ranked, relevant, 5) == 1.0
    assert mrr_at(["x", "a"], relevant) == 0.5
    assert mrr_at(["x"], relevant) == 0.0
    assert hit_at(ranked, relevant) == 1.0
    assert ndcg_at(["a", "b"], relevant) == pytest.approx(1.0)
    assert ndcg_at(["x", "a"], {"a"}) == pytest.approx(1 / 1.5849625)
    assert recall_at(ranked, set(), 5) == 0.0 and ndcg_at(ranked, set()) == 0.0
    assert percentile([], 0.5) == 0.0 and percentile([1, 2, 3, 4], 0.95) == 4


@pytest.mark.slow
def test_metrics_match_ranx() -> None:
    ranx = pytest.importorskip("ranx")
    runs = {"q1": ["a", "x", "b"], "q2": ["y", "c"], "q3": ["z"]}
    rels = {"q1": {"a", "b"}, "q2": {"c"}, "q3": {"w"}}
    qrels = ranx.Qrels({q: dict.fromkeys(r, 1) for q, r in rels.items()})
    run = ranx.Run({q: {d: float(10 - i) for i, d in enumerate(r)} for q, r in runs.items()})
    theirs = ranx.evaluate(qrels, run, ["recall@5", "mrr@10", "ndcg@10", "hit_rate@1"])
    mine = [metrics_for(runs[q], rels[q]) for q in runs]
    for key, ranx_key in [
        ("recall@5", "recall@5"),
        ("mrr@10", "mrr@10"),
        ("ndcg@10", "ndcg@10"),
        ("hit@1", "hit_rate@1"),
    ]:
        assert sum(m[key] for m in mine) / 3 == pytest.approx(theirs[ranx_key], abs=1e-6)


async def test_resolve_and_evaluate(
    tmp_path: Path, retriever: Retriever, sample_chunks: list[ChunkRecord]
) -> None:
    items = [
        GoldenItem(
            id="q1",
            question="ratio de liquidité minimum",
            lang="fr",
            subset="fr->fr",
            relevant=[RelevantRef(doc_id="bct-circ-2014-14-fr", article="1")],
        ),
        GoldenItem(
            id="a1",
            question="تأجيل سداد أقساط القروض",
            lang="ar",
            subset="ar->ar",
            relevant=[RelevantRef(doc_id="bct-circ-2020-07-ar", article="2")],
        ),
        GoldenItem(
            id="z1",
            question="introuvable",
            lang="fr",
            subset="fr->fr",
            relevant=[RelevantRef(doc_id="absent", article="9")],
        ),
    ]
    resolved, missing = resolve_golden(items, sample_chunks)
    assert missing == ["z1: absent / article 9"] and resolved[0].relevant_chunk_ids
    path = tmp_path / "golden.json"
    save_golden(path, resolved[:2])
    loaded = load_golden(path)
    report = await evaluate_mode(retriever, loaded, "hybrid", top_k=5)
    assert report.overall["recall@5"] == 1.0
    assert set(report.by_subset) == {"fr->fr", "ar->ar"} and report.by_subset["ar->ar"]["n"] == 1
    assert "total" in report.latency_ms and report.runs["q1"]
    fiche = render_fiche([report], len(loaded), {"Encodeur": "hash"})
    assert "| hybrid | 1.000" in fiche and "ar->ar (n=1)" in fiche


def test_settings_parse_cors_string() -> None:
    assert Settings(cors_origins="http://a, http://b").cors_origins == ["http://a", "http://b"]  # type: ignore[arg-type]
    assert Settings(cors_origins='["http://c"]').cors_origins == ["http://c"]  # type: ignore[arg-type]


def test_json_logging(capsys: pytest.CaptureFixture[str]) -> None:
    setup_logging("INFO")
    log_event(logging.getLogger("t"), "evt", lang="ar")
    try:
        raise ValueError("x")
    except ValueError:
        logging.getLogger("t").exception("boom")
    out = capsys.readouterr().out.splitlines()
    assert '"msg": "evt"' in out[0] and '"lang": "ar"' in out[0]
    assert '"exc"' in out[1]
    assert JsonFormatter().format(logging.makeLogRecord({"msg": "m"})).startswith("{")


@pytest.mark.slow
def test_ranx_check_counts_empty_results_as_zero() -> None:
    from types import SimpleNamespace

    from scripts.evaluate import ranx_check

    items = [SimpleNamespace(id=q, relevant_chunk_ids=["a"]) for q in ("q1", "q2")]
    scores = ranx_check(SimpleNamespace(runs={"q1": ["a"], "q2": []}), items)  # type: ignore[arg-type]
    assert scores is not None and scores["recall@5"] == 0.5
