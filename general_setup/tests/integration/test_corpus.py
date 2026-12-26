"""Vérifications sur le vrai corpus (``pytest -m integration``). Lentes : OCR des PDF arabes."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.ingestion.extract import tesseract_available
from app.ingestion.manifest import read_manifest, sha256_of
from app.ingestion.pipeline import chunk_corpus, read_chunks
from app.services.evaluation import load_golden, resolve_golden

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data" / "manifest.csv"
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not MANIFEST.exists(), reason="manifeste absent"),
]


def test_manifest_files_exist_and_match_their_hash() -> None:
    for row in read_manifest(MANIFEST):
        path = ROOT / row.file
        assert path.exists(), row.file
        if row.sha256:
            assert sha256_of(path) == row.sha256, f"{row.doc_id} : fichier modifié"


@pytest.mark.skipif(not tesseract_available(), reason="Tesseract requis pour les PDF arabes")
def test_full_corpus_chunks(tmp_path: Path) -> None:
    rows = read_manifest(MANIFEST)
    chunks, stats = chunk_corpus(rows, ROOT, ROOT / "data" / "interim", tables=True)
    by_doc = {s.doc_id: s for s in stats}
    assert len(stats) >= 100
    assert by_doc["bct-recueil--loi-2016-48"].chunks > 150  # loi bancaire : ~200 articles
    ar = [c for c in chunks if c.doc_id == "bct-circ-2020-07-ar"]
    assert {c.article for c in ar} >= {"1", "2", "3", "4"}
    assert any("تأجيل سداد أقساط القروض" in c.content for c in ar)
    assert all(c.page >= 1 for c in chunks)


def test_golden_set_resolves_on_current_chunks() -> None:
    chunks_path = ROOT / "data" / "processed" / "chunks.jsonl"
    if not chunks_path.exists():
        pytest.skip("lancer scripts/ingest.py --dry-run d'abord")
    items, missing = resolve_golden(
        load_golden(ROOT / "data" / "benchmark_golden.json"), read_chunks(chunks_path)
    )
    assert not missing
    assert len(items) >= 40
    assert {i.subset for i in items} == {"fr->fr", "ar->ar", "fr->ar", "ar->fr"}
