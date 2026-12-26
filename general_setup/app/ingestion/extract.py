"""Extraction du texte des PDF, page par page (PyMuPDF), avec OCR Tesseract en secours.

Les PDF arabes de la BCT ont une table de correspondance des polices défectueuse :
le texte extrait contient de mauvaises lettres et des chiffres inversés. Pour eux,
le manifeste demande ``extraction=ocr`` : la page est rendue en image puis lue par
Tesseract (``ara+fra``).
"""

from __future__ import annotations

import logging
import re
import shutil
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from app.ingestion.normalize import arabic_ratio, fix_arabic_ocr

logger = logging.getLogger(__name__)

ExtractionMode = Literal["text", "ocr", "auto"]
MIN_TEXT_CHARS = 50


@dataclass(frozen=True)
class PageText:
    page: int  # numéro de page, à partir de 1
    text: str
    method: Literal["text", "ocr", "empty"]
    n_tables: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PageText:
        return cls(**data)


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def _table_to_text(rows: list[list[str | None]]) -> str:
    """Lignes « a | b | c ». Les colonnes vides sur toutes les lignes (artefacts) sont retirées."""
    cells = [[re.sub(r"\s+", " ", c or "").strip() for c in row] for row in rows]
    width = max((len(r) for r in cells), default=0)
    keep = [j for j in range(width) if any(j < len(r) and r[j] for r in cells)]
    lines = []
    for row in cells:
        values = [row[j] if j < len(row) else "" for j in keep]
        if any(values):
            lines.append(" | ".join(values))
    return "\n".join(lines)


def _page_text_with_tables(page: Any) -> tuple[str, int]:
    """Texte de la page où chaque tableau est remplacé par ses lignes ``a | b | c``."""
    try:
        tables = list(page.find_tables().tables)
    except Exception:  # find_tables peut échouer sur des PDF mal formés
        tables = []
    if not tables:
        return str(page.get_text("text")), 0

    import pymupdf

    rects = [pymupdf.Rect(t.bbox) for t in tables]
    emitted: set[int] = set()
    parts: list[str] = []
    for block in page.get_text("blocks", sort=True):
        x0, y0, x1, y1, text = block[:5]
        rect = pymupdf.Rect(x0, y0, x1, y1)
        inside = next((i for i, r in enumerate(rects) if r.intersects(rect)), None)
        if inside is None:
            parts.append(str(text))
        elif inside not in emitted:
            emitted.add(inside)
            parts.append(_table_to_text(tables[inside].extract()) + "\n")
    for i, table in enumerate(tables):  # tableaux sans bloc de texte associé
        if i not in emitted:
            parts.append(_table_to_text(table.extract()) + "\n")
    return "".join(parts), len(tables)


def _ocr_page(page: Any, language: str, dpi: int) -> str:
    textpage = page.get_textpage_ocr(language=language, dpi=dpi, full=True)
    return str(page.get_text("text", textpage=textpage))


def extract_pages(
    path: Path,
    mode: ExtractionMode = "auto",
    ocr_language: str = "ara+fra",
    ocr_dpi: int = 300,
    tables: bool = True,
) -> list[PageText]:
    """Renvoie le texte de chaque page.

    * ``text`` : couche texte du PDF uniquement ;
    * ``ocr`` : OCR sur toutes les pages (PDF arabes de la BCT) ;
    * ``auto`` : couche texte, puis OCR pour les pages de moins de 50 caractères
      (pages scannées) si Tesseract est installé.
    """
    if path.suffix.lower() in {".md", ".txt"}:
        # textes rédigés par l'équipe : un saut de page = une ligne « <!-- page --> »
        chunks = re.split(r"^<!--\s*page\s*-->\s*$", path.read_text(encoding="utf-8"), flags=re.M)
        return [PageText(i, unicodedata.normalize("NFKC", t), "text") for i, t in enumerate(chunks, start=1)]

    import pymupdf

    if mode == "ocr" and not tesseract_available():
        raise RuntimeError(
            f"{path.name} demande l'OCR mais Tesseract n'est pas installé "
            "(apt install tesseract-ocr tesseract-ocr-ara tesseract-ocr-fra)"
        )

    pages: list[PageText] = []
    with pymupdf.open(path) as doc:
        for page in doc:
            number = page.number + 1
            if mode == "ocr":
                raw = fix_arabic_ocr(unicodedata.normalize("NFKC", _ocr_page(page, ocr_language, ocr_dpi)))
                pages.append(PageText(number, raw, "ocr"))
                continue

            raw, n_tables = _page_text_with_tables(page) if tables else (page.get_text("text"), 0)
            raw = unicodedata.normalize("NFKC", raw)
            if len(raw.strip()) >= MIN_TEXT_CHARS:
                pages.append(PageText(number, raw, "text", n_tables))
            elif mode == "auto" and tesseract_available():
                logger.info("page %s/%s presque vide : OCR", path.name, number)
                ocr = unicodedata.normalize("NFKC", _ocr_page(page, ocr_language, ocr_dpi))
                if arabic_ratio(ocr) > 0.3:
                    ocr = fix_arabic_ocr(ocr)
                pages.append(PageText(number, ocr, "ocr" if ocr.strip() else "empty"))
            else:
                pages.append(PageText(number, raw, "empty" if not raw.strip() else "text"))
    return pages


@dataclass(frozen=True)
class PdfAudit:
    file: str
    pages: int
    low_text_pages: int
    chars: int
    arabic_ratio: float


def audit_pdf(path: Path) -> PdfAudit:
    """Diagnostic rapide : pages sans texte (à passer à l'OCR) et part de lettres arabes."""
    import pymupdf

    with pymupdf.open(path) as doc:
        texts = [unicodedata.normalize("NFKC", p.get_text("text")) for p in doc]
    joined = "".join(texts)
    return PdfAudit(
        file=path.name,
        pages=len(texts),
        low_text_pages=sum(1 for t in texts if len(t.strip()) < MIN_TEXT_CHARS),
        chars=len(joined),
        arabic_ratio=round(arabic_ratio(joined), 3),
    )
