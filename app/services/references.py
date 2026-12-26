"""Références explicites dans une question : « article 2 de la loi 2016-48 », « الفصل 3 من المنشور عدد 6 لسنة 2020 ».

BM25 ne comprend pas la structure d'une référence : ce module retrouve directement le
chunk visé, placé en tête de la liste lexicale avant la fusion RRF.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.ingestion.chunk import AR_ORDINALS
from app.ingestion.models import ChunkRecord
from app.ingestion.normalize import display_clean

_ART_FR = re.compile(r"\b(?:article|art\.?)\s*(premier|1\s*er|\d+)\s*(bis|ter)?", re.I)
_ART_AR = re.compile(
    r"الفصل\s*(\d+|" + "|".join(sorted(map(re.escape, AR_ORDINALS), key=len, reverse=True)) + ")"
)
_NUM = re.compile(r"\b(\d{2,4})\s*[-/]\s*(\d{1,4})\b")
_NUM_AR = re.compile(r"عدد\s*(\d{1,4})\s*لسنة\s*(\d{4})")


@dataclass(frozen=True)
class Reference:
    article: str
    number: str | None


def _norm_number(a: str, b: str) -> str:
    return f"{a}-{int(b):02d}" if len(a) == 4 else f"{a}-{b}"


def parse_reference(query: str) -> Reference | None:
    text = display_clean(query)
    m = _ART_FR.search(text)
    article: str | None = None
    if m:
        raw = m.group(1).lower().replace(" ", "")
        article = "1" if raw in {"premier", "1er"} else raw
        article += (m.group(2) or "").lower()
    else:
        m_ar = _ART_AR.search(text)
        if m_ar:
            raw = m_ar.group(1)
            article = raw if raw.isdigit() else str(AR_ORDINALS[raw])
    if article is None:
        return None
    number = None
    if n := _NUM.search(text):
        number = _norm_number(n.group(1), n.group(2))
    elif n_ar := _NUM_AR.search(text):
        number = _norm_number(n_ar.group(2), n_ar.group(1))
    return Reference(article, number)


def match_reference(ref: Reference, chunks: Iterable[ChunkRecord]) -> list[ChunkRecord]:
    """Chunks de l'article visé ; si un numéro de texte est donné, seulement dans ce texte."""
    if ref.number is None:
        return []  # « article 2 » seul est trop ambigu sur 100 textes
    in_text = re.compile(rf"-{re.escape(ref.number)}(?:-|$)")
    out = [c for c in chunks if c.article == ref.article and in_text.search(c.doc_id)]
    return sorted(out, key=lambda c: (c.doc_id, c.part))
