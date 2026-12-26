"""Évaluation du moteur sur le golden set, avec les ablations du plan.

    python scripts/evaluate.py                       # Qdrant de .env, 4 modes
    python scripts/evaluate.py --modes bm25 hybrid   # une partie des modes
    python scripts/evaluate.py --memory              # Qdrant en mémoire, encodé à la volée
                                                     # (avec EMBEDDING_BACKEND=hash : hors ligne)

Écrit ``data/eval/results.json`` et ``docs/fiche_evaluation_ia.md``. Les métriques sont
recalculées avec ``ranx`` quand il est installé, pour vérifier notre implémentation.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.ingestion.index import ensure_collection, upsert_chunks  # noqa: E402
from app.ingestion.pipeline import read_chunks  # noqa: E402
from app.schemas.search import SearchMode  # noqa: E402
from app.services.evaluation import MODES, ModeReport, evaluate_mode, load_golden, render_fiche  # noqa: E402
from app.services.factory import build_retriever  # noqa: E402
from app.services.retriever import Retriever  # noqa: E402


def ranx_check(report: ModeReport, items: list, k: int = 10) -> dict[str, float] | None:
    try:
        from ranx import Qrels, Run, evaluate
    except ImportError:
        return None
    qrels = Qrels({i.id: dict.fromkeys(i.relevant_chunk_ids, 1) for i in items})
    # une question sans résultat compte pour zéro (Qrels n'est pas itérable : on complète ici)
    run = Run(
        {
            i.id: {cid: float(k - r) for r, cid in enumerate(report.runs.get(i.id, []))} or {"__none__": 0.0}
            for i in items
        }
    )
    scores = evaluate(qrels, run, ["recall@5", "recall@10", "mrr@10", "ndcg@10", "hit_rate@1"])
    return {k: round(float(v), 4) for k, v in scores.items()}


async def load_memory_index(retriever: Retriever) -> None:
    chunks = read_chunks(get_settings().chunks_path)
    await ensure_collection(retriever.client, retriever.collection, retriever.embedder.dim)
    for start in range(0, len(chunks), 64):
        part = chunks[start : start + 64]
        vectors = await asyncio.to_thread(retriever.embedder.encode, [c.text_to_embed for c in part])
        await upsert_chunks(retriever.client, retriever.collection, part, vectors)


async def run(modes: list[SearchMode], memory: bool, golden: Path, top_k: int) -> None:
    settings = get_settings()
    if memory:
        settings = settings.model_copy(update={"qdrant_url": ":memory:"})
    retriever = build_retriever(settings)
    if memory:
        print("encodage du corpus en mémoire…")
        await load_memory_index(retriever)
    items = load_golden(golden)
    if any(not i.relevant_chunk_ids for i in items):
        raise SystemExit("relevant_chunk_ids vides : lancer d'abord python scripts/golden_draft.py --resolve")
    reports = []
    for mode in modes:
        report = await evaluate_mode(retriever, items, mode, top_k)
        reports.append(report)
        check = ranx_check(report, items, top_k)
        print(f"{mode:14} " + "  ".join(f"{k}={v:.3f}" for k, v in report.overall.items()))
        if check:
            print(f"{'  (ranx)':14} " + "  ".join(f"{k}={v:.3f}" for k, v in check.items()))
    await retriever.client.close()

    setup = {
        "Encodeur": retriever.embedder.name,
        "Reranker": retriever.reranker.name,
        "Candidats par liste (top_n)": str(settings.retrieval_top_n),
        "k de la fusion RRF": str(settings.rrf_k),
        "Filtres": "statut et niveau d'accès ignorés (toutes les sources)",
    }
    out = ROOT / "data" / "eval"
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(
        json.dumps([r.model_dump() for r in reports], ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (ROOT / "docs" / "fiche_evaluation_ia.md").write_text(
        render_fiche(reports, len(items), setup), encoding="utf-8"
    )
    print("résultats : data/eval/results.json, docs/fiche_evaluation_ia.md")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--modes", nargs="*", default=list(MODES), choices=list(MODES))
    parser.add_argument("--memory", action="store_true", help="Qdrant en mémoire")
    parser.add_argument("--golden", type=Path, default=ROOT / "data" / "benchmark_golden.json")
    parser.add_argument("--top-k", type=int, default=10)
    args = parser.parse_args()
    asyncio.run(run(args.modes, args.memory, args.golden, args.top_k))


if __name__ == "__main__":
    main()
