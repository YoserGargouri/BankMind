"""Nettoyage des pages : en-têtes et pieds de page répétés, numéros de page, paragraphes."""

from __future__ import annotations

import re
from collections import Counter

from app.ingestion.normalize import display_clean

_PAGE_NUMBER = re.compile(
    r"^\s*(?:[-–—]?\s*\d{1,4}\s*[-–—]?|page\s*\d+\s*(?:/|sur)\s*\d+|\d+\s*/\s*\d+)\s*$", re.I
)
_LIST_START = re.compile(r"^\s*(?:[-–•▪●*]|\(?[a-zA-Z0-9]{1,3}[).]|[ivxIVX]{1,4}[).-])\s")
_SENTENCE_END = re.compile(r"[.:;!?»)]\s*$")
_HEADING = re.compile(
    r"^\s*(?:Article|ARTICLE|Art\.|TITRE|Titre|CHAPITRE|Chapitre|SECTION|Section|ANNEXE|Annexe|"
    r"الفصل|الباب|القسم|ملحق)\b"
)
_HEADING_I = re.compile(_HEADING.pattern, re.I)


def _line_key(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def remove_repeated_lines(pages: list[str], min_pages: int = 3, ratio: float = 0.5) -> list[str]:
    """Supprime les lignes qui reviennent sur plus de ``ratio`` des pages (en-têtes, pieds)."""
    if len(pages) < min_pages:
        return pages
    counts: Counter[str] = Counter()
    for page in pages:
        counts.update({_line_key(ln) for ln in page.splitlines() if ln.strip()})
    threshold = max(2, int(len(pages) * ratio))
    repeated = {k for k, n in counts.items() if n >= threshold and len(k) < 120 and not _HEADING_I.match(k)}
    return ["\n".join(ln for ln in p.splitlines() if _line_key(ln) not in repeated) for p in pages]


def strip_page_numbers(text: str) -> str:
    return "\n".join(ln for ln in text.splitlines() if not _PAGE_NUMBER.match(ln))


def reflow(text: str) -> str:
    """Recolle les lignes coupées par la mise en page en paragraphes.

    Un saut de ligne est gardé après une fin de phrase, avant une puce ou un titre.
    """
    out: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            if out and out[-1] != "":
                out.append("")
            continue
        if (
            out
            and out[-1] != ""
            and not _SENTENCE_END.search(out[-1])
            and not _LIST_START.match(line)
            and not _HEADING.match(line)
            and not (_HEADING.match(out[-1]) and len(out[-1]) < 40)  # titre seul sur sa ligne
        ):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return "\n".join(out).strip()


def clean_pages(pages: list[str]) -> list[str]:
    """Pipeline de nettoyage appliqué à toutes les pages d'un document."""
    pages = [display_clean(p) for p in pages]
    pages = remove_repeated_lines(pages)
    pages = [strip_page_numbers(p) for p in pages]
    return [display_clean(reflow(p)) for p in pages]
