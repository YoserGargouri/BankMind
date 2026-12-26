"""Évaluation du moteur sur le golden set : Recall@k, MRR@10, NDCG@10, Hit@1, latences.

Chaque question cite ses passages attendus par ``(doc_id, article)`` ; ``resolve_golden``
les traduit en ``relevant_chunk_ids`` (toutes les parties de l'article). Le golden set
reste ainsi valable quand le découpage change.
"""

from __future__ import annotations

import json
import math
import statistics
import time
from collections import defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.ingestion.models import ChunkRecord, Lang
from app.schemas.search import SearchFilters, SearchMode
from app.services.retriever import Retriever

Subset = Literal["fr->fr", "ar->ar", "fr->ar", "ar->fr"]
MODES: tuple[SearchMode, ...] = ("bm25", "dense", "hybrid", "hybrid_rerank")


class RelevantRef(BaseModel):
    doc_id: str
    article: str


class GoldenItem(BaseModel):
    id: str
    question: str
    lang: Lang
    subset: Subset
    relevant: list[RelevantRef] = Field(min_length=1)
    relevant_chunk_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    author: str = ""
    validated_by: str = ""


def load_golden(path: Path) -> list[GoldenItem]:
    return [GoldenItem.model_validate(x) for x in json.loads(path.read_text(encoding="utf-8"))]


def save_golden(path: Path, items: Sequence[GoldenItem]) -> None:
    path.write_text(
        json.dumps([i.model_dump() for i in items], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def resolve_golden(
    items: Sequence[GoldenItem], chunks: Iterable[ChunkRecord]
) -> tuple[list[GoldenItem], list[str]]:
    """Remplit ``relevant_chunk_ids``. Renvoie aussi les références introuvables."""
    index: dict[tuple[str, str], list[str]] = defaultdict(list)
    for c in chunks:
        index[(c.doc_id, c.article)].append(c.chunk_id)
    missing: list[str] = []
    out = []
    for item in items:
        ids: list[str] = []
        for ref in item.relevant:
            found = index.get((ref.doc_id, ref.article))
            if not found:
                missing.append(f"{item.id}: {ref.doc_id} / article {ref.article}")
            ids.extend(found or [])
        out.append(item.model_copy(update={"relevant_chunk_ids": ids}))
    return out, missing


# --- métriques (vérifiées contre ranx dans les tests) ---------------------------------


def recall_at(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return 0.0
    return len(set(ranked[:k]) & relevant) / len(relevant)


def mrr_at(ranked: Sequence[str], relevant: set[str], k: int = 10) -> float:
    for i, doc in enumerate(ranked[:k], start=1):
        if doc in relevant:
            return 1.0 / i
    return 0.0


def ndcg_at(ranked: Sequence[str], relevant: set[str], k: int = 10) -> float:
    dcg = sum(1.0 / math.log2(i + 1) for i, d in enumerate(ranked[:k], start=1) if d in relevant)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(relevant), k) + 1))
    return dcg / ideal if ideal else 0.0


def hit_at(ranked: Sequence[str], relevant: set[str], k: int = 1) -> float:
    return 1.0 if set(ranked[:k]) & relevant else 0.0


def article_recall_at(ranked_parents: Sequence[str], relevant_parents: set[str], k: int) -> float:
    """Recall au niveau article : un article long coupé en 3 compte une fois."""
    return recall_at(list(dict.fromkeys(ranked_parents)), relevant_parents, k)


def metrics_for(ranked: Sequence[str], relevant: set[str]) -> dict[str, float]:
    return {
        "recall@5": recall_at(ranked, relevant, 5),
        "recall@10": recall_at(ranked, relevant, 10),
        "mrr@10": mrr_at(ranked, relevant, 10),
        "ndcg@10": ndcg_at(ranked, relevant, 10),
        "hit@1": hit_at(ranked, relevant, 1),
    }


def percentile(values: Sequence[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))
    return ordered[idx]


class ModeReport(BaseModel):
    mode: SearchMode
    overall: dict[str, float]
    by_subset: dict[str, dict[str, float]]
    latency_ms: dict[str, dict[str, float]]
    per_question: dict[str, dict[str, float]]
    runs: dict[str, list[str]] = Field(default_factory=dict, description="classement par question")


def _mean(rows: list[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    return {k: round(statistics.mean(r[k] for r in rows), 4) for k in rows[0]}


async def evaluate_mode(
    retriever: Retriever,
    items: Sequence[GoldenItem],
    mode: SearchMode,
    top_k: int = 10,
    filters: SearchFilters | None = None,
) -> ModeReport:
    flt = filters or SearchFilters(status=None, access_levels=["public", "interne"])
    per_q: dict[str, dict[str, float]] = {}
    runs: dict[str, list[str]] = {}
    subsets: dict[str, list[dict[str, float]]] = defaultdict(list)
    steps: dict[str, list[float]] = defaultdict(list)
    for item in items:
        start = time.perf_counter()
        result = await retriever.search(item.question, top_k, flt, mode)
        steps["total"].append((time.perf_counter() - start) * 1000)
        for step, ms in result.timings_ms.items():
            steps[step].append(ms)
        ranked = [h.chunk_id for h in result.hits]
        relevant = set(item.relevant_chunk_ids)
        m = metrics_for(ranked, relevant)
        parents = {f"{r.doc_id}#{r.article}" for r in item.relevant}
        m["article_recall@5"] = article_recall_at(
            [f"{h.doc_id}#{h.article}" for h in result.hits], parents, 5
        )
        per_q[item.id] = m
        runs[item.id] = ranked
        subsets[item.subset].append(m)
    latency = {
        s: {"p50": round(percentile(v, 0.5), 1), "p95": round(percentile(v, 0.95), 1)}
        for s, v in steps.items()
    }
    return ModeReport(
        mode=mode,
        overall=_mean(list(per_q.values())),
        by_subset={s: {**_mean(rows), "n": len(rows)} for s, rows in sorted(subsets.items())},
        latency_ms=latency,
        per_question=per_q,
        runs=runs,
    )


def render_fiche(reports: Sequence[ModeReport], n_questions: int, setup: dict[str, str]) -> str:
    """Fiche d'évaluation (``docs/fiche_evaluation_ia.md``)."""
    keys = ["recall@5", "recall@10", "mrr@10", "ndcg@10", "hit@1", "article_recall@5"]
    lines = [
        "# Fiche d'évaluation du moteur de recherche",
        "",
        f"Golden set : {n_questions} questions (`data/benchmark_golden.json`). Générée par `scripts/evaluate.py`.",
        "",
        "| Réglage | Valeur |",
        "| --- | --- |",
        *[f"| {k} | {v} |" for k, v in setup.items()],
        "",
        "## Ablations (toutes les questions)",
        "",
        "| Mode | " + " | ".join(keys) + " | latence p50 (ms) | latence p95 (ms) |",
        "| --- |" + " --- |" * (len(keys) + 2),
    ]
    for r in reports:
        total = r.latency_ms.get("total", {"p50": 0.0, "p95": 0.0})
        lines.append(
            f"| {r.mode} | "
            + " | ".join(f"{r.overall.get(k, 0):.3f}" for k in keys)
            + f" | {total['p50']:.0f} | {total['p95']:.0f} |"
        )
    lines += ["", "## Par sous-ensemble de langues (Recall@5)", ""]
    subsets = sorted({s for r in reports for s in r.by_subset})
    lines += [
        "| Mode | "
        + " | ".join(f"{s} (n={int(reports[0].by_subset.get(s, {}).get('n', 0))})" for s in subsets)
        + " |"
    ]
    lines += ["| --- |" + " --- |" * len(subsets)]
    for r in reports:
        lines.append(
            f"| {r.mode} | "
            + " | ".join(f"{r.by_subset.get(s, {}).get('recall@5', 0):.3f}" for s in subsets)
            + " |"
        )
    lines += [
        "",
        "## Latence par étape (dernier mode)",
        "",
        "| Étape | p50 (ms) | p95 (ms) |",
        "| --- | --- | --- |",
    ]
    for step, v in reports[-1].latency_ms.items():
        lines.append(f"| {step} | {v['p50']:.1f} | {v['p95']:.1f} |")
    lines.append("")
    return "\n".join(lines)
