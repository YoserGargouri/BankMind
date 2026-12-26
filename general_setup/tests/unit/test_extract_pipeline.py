from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest

from app.ingestion.extract import PageText, audit_pdf, extract_pages, tesseract_available
from app.ingestion.manifest import ManifestRow, sha256_of
from app.ingestion.pipeline import chunk_corpus, load_pages, read_chunks, standalone_identities, write_chunks
from app.ingestion.report import render_volumetrie


def make_pdf(path: Path, pages: list[str], table: bool = False) -> Path:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), text, fontsize=11)
        if table:
            for i, y in enumerate((300, 320, 340)):
                for j, x in enumerate((72, 200, 330)):
                    page.draw_rect(pymupdf.Rect(x, y, x + 128, y + 20))
                    page.insert_text((x + 4, y + 14), f"c{i}{j}", fontsize=9)
    doc.save(path)
    return path


LONG = "Article premier : Les banques doivent respecter un ratio de liquidité de 100 pour cent.\nArticle 2 : Fin."


def test_extract_text_pages_and_empty_page(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "doc.pdf", [LONG, ""])
    pages = extract_pages(pdf, mode="text")
    assert [p.page for p in pages] == [1, 2]
    assert pages[0].method == "text" and "ratio de liquidité" in pages[0].text
    assert pages[1].method == "empty"
    assert PageText.from_dict(pages[0].to_dict()) == pages[0]


def test_extract_tables_as_rows(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "table.pdf", [LONG], table=True)
    page = extract_pages(pdf, mode="text", tables=True)[0]
    assert page.n_tables >= 1
    assert "c00 | c01 | c02" in page.text


def test_extract_markdown_source(tmp_path: Path) -> None:
    md = tmp_path / "policy.md"
    md.write_text("Article premier : a\n<!-- page -->\nArticle 2 : b", encoding="utf-8")
    pages = extract_pages(md)
    assert [p.page for p in pages] == [1, 2]


def test_ocr_mode_requires_tesseract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf = make_pdf(tmp_path / "x.pdf", [LONG])
    monkeypatch.setattr("app.ingestion.extract.tesseract_available", lambda: False)
    with pytest.raises(RuntimeError, match="Tesseract"):
        extract_pages(pdf, mode="ocr")


@pytest.mark.skipif(not tesseract_available(), reason="Tesseract non installé")
def test_auto_mode_ocrs_scanned_page(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    pix_src = pymupdf.open()
    src = pix_src.new_page()
    src.insert_text((72, 100), "Ratio de liquidite des banques", fontsize=28)
    image = src.get_pixmap(dpi=150)
    page.insert_image(page.rect, pixmap=image)
    doc.save(tmp_path / "scan.pdf")
    pages = extract_pages(tmp_path / "scan.pdf", mode="auto", ocr_language="fra")
    assert pages[0].method == "ocr"
    assert "liquidite" in pages[0].text.lower()


def test_audit_pdf(tmp_path: Path) -> None:
    audit = audit_pdf(make_pdf(tmp_path / "a.pdf", [LONG, ""]))
    assert audit.pages == 2 and audit.low_text_pages == 1 and audit.arabic_ratio == 0.0


def _row(doc_id: str, file: str, **kw: object) -> ManifestRow:
    data = dict(
        doc_id=doc_id,
        title="Ratio",
        source=f"Circulaire {doc_id}",
        category="circulaire",
        lang="fr",
        file=file,
        extraction="text",
    )
    data.update(kw)
    return ManifestRow.model_validate(data)


def test_load_pages_uses_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_pdf(tmp_path / "a.pdf", [LONG])
    row = _row("doc-a", "a.pdf")
    first = load_pages(row, tmp_path, tmp_path / "interim")
    cache = tmp_path / "interim" / "doc-a.pages.jsonl"
    assert json.loads(cache.read_text().splitlines()[0])["extraction"] == "text"

    def boom(*_: object, **__: object) -> None:
        raise AssertionError("le cache aurait dû servir")

    monkeypatch.setattr("app.ingestion.pipeline.extract_pages", boom)
    assert load_pages(row, tmp_path, tmp_path / "interim") == first
    with pytest.raises(FileNotFoundError):
        load_pages(_row("doc-b", "missing.pdf"), tmp_path, tmp_path / "interim")


def test_chunk_corpus_with_compendium_and_report(tmp_path: Path) -> None:
    make_pdf(tmp_path / "circ.pdf", [LONG])
    make_pdf(
        tmp_path / "recueil.pdf",
        [
            "SOMMAIRE",
            "LOI N°2016-48 DU 11 JUILLET 2016, RELATIVE AUX BANQUES\n\nArticle 1er : objet de la loi.",
            "CIRCULAIRE AUX BANQUES N°2014-14 DU 10 NOVEMBRE 2014\n\nArticle 1 : doublon.",
        ],
    )
    rows = [
        _row("bct-circ-2014-14-fr", "circ.pdf", number="2014-14", sha256=sha256_of(tmp_path / "circ.pdf")),
        _row("bct-recueil", "recueil.pdf", category="recueil", split="compendium"),
    ]
    assert standalone_identities(rows) == {("circulaire", "2014-14")}
    chunks, stats = chunk_corpus(rows, tmp_path, tmp_path / "interim", tables=False)
    assert {s.doc_id for s in stats} == {"bct-circ-2014-14-fr", "bct-recueil--loi-2016-48"}
    out = tmp_path / "chunks.jsonl"
    assert write_chunks(chunks, out) == len(chunks)
    assert [c.chunk_id for c in read_chunks(out)] == [c.chunk_id for c in chunks]
    report = render_volumetrie(stats, chunks, 1.0)
    assert "| Textes indexés (après découpage du recueil) | 2 |" in report
    assert "`bct-recueil`" in report
