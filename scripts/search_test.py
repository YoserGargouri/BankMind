"""Recherche en ligne de commande : Top-k avec scores, pour la démo et le débogage.

python scripts/search_test.py "Quel est le ratio de liquidité minimum ?"
python scripts/search_test.py "تأجيل أقساط القروض" --lang ar --top-k 3
python scripts/search_test.py "taux d'endettement" --interne --mode bm25
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.schemas.search import SearchFilters  # noqa: E402
from app.services.evaluation import MODES  # noqa: E402
from app.services.factory import build_retriever  # noqa: E402


async def run(args: argparse.Namespace) -> None:
    retriever = build_retriever(get_settings())
    flt = SearchFilters(
        lang=args.lang,
        status=None if args.all_status else "en_vigueur",
        category=args.category,
        access_levels=["public", "interne"] if args.interne else ["public"],
    )
    result = await retriever.search(args.query, args.top_k, flt, args.mode)
    await retriever.client.close()
    print(f"langue de la question : {result.query_lang} · mode : {result.mode} · {result.timings_ms}")
    for h in result.hits:
        scores = f"rrf={h.score_rrf}" + (
            f" rerank={h.score_rerank:.3f}" if h.score_rerank is not None else ""
        )
        print(f"\n#{h.rank} {h.source} — {h.article_label} (p. {h.page}, {h.lang}) {scores}")
        print("   " + h.content[:300].replace("\n", " ") + ("…" if len(h.content) > 300 else ""))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("query")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--lang", choices=["fr", "ar"])
    parser.add_argument("--category")
    parser.add_argument("--mode", default="hybrid_rerank", choices=list(MODES))
    parser.add_argument("--interne", action="store_true", help="inclut les documents internes")
    parser.add_argument("--all-status", action="store_true", help="inclut les textes abrogés")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
