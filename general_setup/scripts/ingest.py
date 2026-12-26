"""Ingestion du corpus : manifeste → extraction → chunks → bge-m3 → Qdrant.

    python scripts/ingest.py                 # tout le corpus, mise à jour idempotente
    python scripts/ingest.py --recreate      # supprime et recrée la collection
    python scripts/ingest.py --only bct-circ-2023-02-fr
    python scripts/ingest.py --dry-run       # chunks.jsonl + fiche de volumétrie, sans Qdrant
    python scripts/ingest.py --force-extract # ignore le cache data/interim/

Relancer le script ne crée pas de doublons : chaque chunk a un identifiant stable
(UUID v5 de doc_id + article + partie) et Qdrant fait un upsert.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.ingestion.chunk import estimate_tokens  # noqa: E402
from app.ingestion.index import (  # noqa: E402
    count_points,
    delete_stale,
    ensure_collection,
    upsert_chunks,
)
from app.ingestion.manifest import read_manifest  # noqa: E402
from app.ingestion.models import ChunkRecord  # noqa: E402
from app.ingestion.pipeline import DocStats, chunk_corpus, read_chunks, write_chunks  # noqa: E402
from app.ingestion.report import render_volumetrie  # noqa: E402
from app.services.embeddings import build_embedder  # noqa: E402
from app.services.factory import build_qdrant  # noqa: E402

logger = logging.getLogger("ingest")


def token_counter(model: str) -> Callable[[str], int]:
    """Tokenizer réel de bge-m3 s'il est installé, sinon l'estimation (≈ 3 caractères/token)."""
    try:
        from transformers import AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(model)
        logger.info("comptage des tokens avec le tokenizer %s", model)
        return lambda text: len(tokenizer.encode(text, add_special_tokens=False))
    except Exception:
        logger.warning("tokenizer %s indisponible : estimation à 3 caractères par token", model)
        return estimate_tokens


def write_volumetrie(
    stats: list[DocStats],
    chunks: list[ChunkRecord],
    path: Path,
    seconds: float,
    count: Callable[[str], int],
) -> None:
    sizes = [count(c.text_to_embed) for c in chunks]
    path.write_text(render_volumetrie(stats, chunks, seconds, sizes), encoding="utf-8")


async def index(chunks: list[ChunkRecord], recreate: bool, batch: int) -> None:
    settings = get_settings()
    embedder = build_embedder(settings)
    client = build_qdrant(settings)
    try:
        created = await ensure_collection(client, settings.qdrant_collection, embedder.dim, recreate)
        logger.info("collection %s %s", settings.qdrant_collection, "créée" if created else "existante")
        t0 = time.perf_counter()
        for start in range(0, len(chunks), batch):
            part = chunks[start : start + batch]
            vectors = await asyncio.to_thread(embedder.encode, [c.text_to_embed for c in part])
            await upsert_chunks(client, settings.qdrant_collection, part, vectors, batch_size=batch)
            done = start + len(part)
            rate = done / max(1e-6, time.perf_counter() - t0)
            print(
                f"\r  encodage + upsert : {done}/{len(chunks)} chunks ({rate:.1f}/s)",
                end="",
                flush=True,
            )
        print()
        removed = await delete_stale(
            client,
            settings.qdrant_collection,
            {c.doc_id for c in chunks},
            {c.chunk_id for c in chunks},
        )
        if removed:
            logger.info("%d anciens points supprimés", removed)
        total = await count_points(client, settings.qdrant_collection)
        logger.info("Qdrant : %d points dans %s", total, settings.qdrant_collection)
    finally:
        await client.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--manifest", type=Path, default=ROOT / "data" / "manifest.csv")
    parser.add_argument("--only", nargs="*", help="doc_id à (ré)ingérer")
    parser.add_argument("--recreate", action="store_true", help="supprime et recrée la collection")
    parser.add_argument("--dry-run", action="store_true", help="sans encodage ni Qdrant")
    parser.add_argument("--force-extract", action="store_true", help="ignore le cache d'extraction")
    parser.add_argument("--no-tables", action="store_true", help="sans détection des tableaux (plus rapide)")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument(
        "--from-chunks", action="store_true", help="indexe data/processed/chunks.jsonl tel quel"
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    t0 = time.perf_counter()

    if args.from_chunks:
        chunks = read_chunks(settings.chunks_path)
    else:
        rows = read_manifest(args.manifest)
        count = token_counter(settings.embedding_model)
        chunks, stats = chunk_corpus(
            rows,
            ROOT,
            ROOT / "data" / "interim",
            force=args.force_extract,
            tables=not args.no_tables,
            max_tokens=settings.chunk_max_tokens,
            overlap_tokens=settings.chunk_overlap_tokens,
            count=count,
        )
        if args.only:
            wanted = set(args.only)
            chunks_out = [c for c in chunks if c.doc_id in wanted or c.doc_id.split("--")[0] in wanted]
        else:
            chunks_out = chunks
        if not args.only:  # chunks.jsonl décrit toujours le corpus entier (index BM25)
            n = write_chunks(chunks, settings.chunks_path)
            logger.info("%d chunks écrits dans %s", n, settings.chunks_path.relative_to(ROOT))
            write_volumetrie(
                stats,
                chunks,
                ROOT / "docs" / "fiche_volumetrie.md",
                time.perf_counter() - t0,
                count,
            )
            (ROOT / "data" / "processed" / "stats.json").write_text(
                json.dumps([s.to_dict() for s in stats], ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
        chunks = chunks_out

    if args.dry_run:
        logger.info("--dry-run : %d chunks prêts, Qdrant non modifié", len(chunks))
        return
    asyncio.run(index(chunks, args.recreate, args.batch_size))
    logger.info("terminé en %.0f s", time.perf_counter() - t0)


if __name__ == "__main__":
    main()
