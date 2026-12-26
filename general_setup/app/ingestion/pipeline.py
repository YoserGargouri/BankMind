"""Orchestration : manifeste → pages extraites (cache) → textes → chunks validés."""

from __future__ import annotations

import json
import logging
import statistics
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from app.ingestion.chunk import TokenCounter, chunk_document, estimate_tokens
from app.ingestion.clean import clean_pages
from app.ingestion.compendium import identity, split_compendium
from app.ingestion.extract import PageText, extract_pages
from app.ingestion.manifest import ManifestRow, sha256_of
from app.ingestion.models import ChunkRecord, DocumentMeta

logger = logging.getLogger(__name__)


@dataclass
class DocStats:
    doc_id: str
    parent: str
    source: str
    lang: str
    category: str
    status: str
    pages: int
    ocr_pages: int
    tables: int
    chunks: int
    avg_tokens: float
    max_tokens: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def load_pages(
    row: ManifestRow, root: Path, interim_dir: Path, force: bool = False, tables: bool = True
) -> list[PageText]:
    """Pages extraites d'un fichier, mises en cache dans ``data/interim/<doc_id>.pages.jsonl``.

    Le cache est réutilisé tant que l'empreinte SHA-256 du PDF et le mode d'extraction
    n'ont pas changé (l'OCR d'un PDF arabe prend une dizaine de secondes).
    """
    path = root / row.file
    if not path.exists():
        raise FileNotFoundError(f"{row.doc_id} : fichier introuvable {row.file}")
    digest = sha256_of(path)
    if row.sha256 and row.sha256 != digest:
        logger.warning("%s : le fichier a changé depuis l'écriture du manifeste", row.doc_id)
    cache = interim_dir / f"{row.doc_id}.pages.jsonl"
    key = {"sha256": digest, "extraction": row.extraction, "tables": tables}
    if cache.exists() and not force:
        with cache.open(encoding="utf-8") as fh:
            header = json.loads(fh.readline())
            if header == key:
                return [PageText.from_dict(json.loads(line)) for line in fh if line.strip()]
    pages = extract_pages(path, mode=row.extraction, tables=tables)
    interim_dir.mkdir(parents=True, exist_ok=True)
    with cache.open("w", encoding="utf-8") as fh:
        fh.write(json.dumps(key) + "\n")
        for page in pages:
            fh.write(json.dumps(page.to_dict(), ensure_ascii=False) + "\n")
    return pages


def standalone_identities(rows: Iterable[ManifestRow]) -> set[tuple[str, str]]:
    """Textes déjà fournis en fichier séparé : ils ne seront pas repris depuis le recueil."""
    return {identity(r.category, r.number, r.date) for r in rows if r.split == "none" and r.number}


def documents_for(
    row: ManifestRow, pages: list[PageText], skip: set[tuple[str, str]]
) -> list[tuple[DocumentMeta, list[tuple[int, str]]]]:
    raw = [(p.page, p.text) for p in pages]
    if row.split == "compendium":
        return [(sub.meta, sub.pages) for sub in split_compendium(row.to_meta(), raw, skip)]
    return [(row.to_meta(), raw)]


def chunk_corpus(
    rows: list[ManifestRow],
    root: Path,
    interim_dir: Path,
    *,
    force: bool = False,
    tables: bool = True,
    max_tokens: int = 512,
    overlap_tokens: int = 64,
    count: TokenCounter = estimate_tokens,
) -> tuple[list[ChunkRecord], list[DocStats]]:
    skip = standalone_identities(rows)
    chunks: list[ChunkRecord] = []
    stats: list[DocStats] = []
    for row in rows:
        pages = load_pages(row, root, interim_dir, force=force, tables=tables)
        methods = {p.page: p for p in pages}
        for meta, doc_pages in documents_for(row, pages, skip):
            numbers = [n for n, _ in doc_pages]
            cleaned = clean_pages([t for _, t in doc_pages])
            doc_chunks = chunk_document(
                meta, list(zip(numbers, cleaned, strict=True)), max_tokens, overlap_tokens, count
            )
            if not doc_chunks:
                logger.warning("%s : aucun texte exploitable", meta.doc_id)
                continue
            sizes = [count(c.text_to_embed) for c in doc_chunks]
            stats.append(
                DocStats(
                    doc_id=meta.doc_id,
                    parent=row.doc_id,
                    source=meta.source,
                    lang=meta.lang,
                    category=meta.category,
                    status=meta.status,
                    pages=len(numbers),
                    ocr_pages=sum(1 for n in numbers if methods[n].method == "ocr"),
                    tables=sum(methods[n].n_tables for n in numbers),
                    chunks=len(doc_chunks),
                    avg_tokens=round(statistics.mean(sizes), 1),
                    max_tokens=max(sizes),
                )
            )
            chunks.extend(doc_chunks)
    ids = [c.chunk_id for c in chunks]
    if len(ids) != len(set(ids)):
        raise ValueError("chunk_id en double : vérifier les doc_id du manifeste")
    return chunks, stats


def write_chunks(chunks: Iterable[ChunkRecord], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as fh:
        for chunk in chunks:
            fh.write(chunk.model_dump_json() + "\n")
            n += 1
    return n


def read_chunks(path: Path) -> list[ChunkRecord]:
    with path.open(encoding="utf-8") as fh:
        return [ChunkRecord.model_validate_json(line) for line in fh if line.strip()]
