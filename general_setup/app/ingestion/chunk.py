"""Découpage des textes réglementaires par article (français « Article », arabe « الفصل »).

Règles :

* le préambule (« Vu la loi… ») forme son propre chunk : il contient la chaîne des
  textes modifiés ;
* un titre d'article n'est accepté que si son numéro ne recule pas : « Article 5 de la
  loi » cité en début de ligne ne coupe pas le texte ;
* un article cité dans un texte modificatif (« Article 10 bis (nouveau) ») reste dans
  l'article qui le cite ;
* un article de plus de ``max_tokens`` est coupé par paragraphes avec un recouvrement
  de ``overlap_tokens`` ; ses morceaux partagent le même ``parent_id``.
"""

from __future__ import annotations

import bisect
import math
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from app.ingestion.models import ChunkRecord, DocumentMeta, Lang
from app.ingestion.normalize import search_normalize

CHUNK_NAMESPACE = uuid.UUID("6f1c2b8e-4c1a-5d0e-9b1f-0b5a4e8d2c71")

_SUFFIX = r"bis|ter|quater|quinquies|sexies|septies|octies"
ARTICLE_FR = re.compile(
    rf"^(?:Article|ARTICLE|Art\.?)\s*(?P<num>premier|PREMIER|Premier|1\s*er|\d+)"
    rf"(?:\s*(?P<suffix>{_SUFFIX}|{_SUFFIX.upper()}))?"
    r"\s*(?P<new>\((?:nouveau|nouveaux|nouvelle|ancien|NOUVEAU)\))?"
    r"\s*(?=[-–—:.]|$)",
    re.M,
)

AR_ORDINALS: dict[str, int] = {
    "الأول": 1, "الاول": 1, "الثاني": 2, "الثالث": 3, "الرابع": 4, "الخامس": 5,
    "السادس": 6, "السابع": 7, "الثامن": 8, "التاسع": 9, "العاشر": 10,
    "الحادي عشر": 11, "الثاني عشر": 12, "الثالث عشر": 13, "الرابع عشر": 14,
    "الخامس عشر": 15, "السادس عشر": 16, "السابع عشر": 17, "الثامن عشر": 18,
    "التاسع عشر": 19, "العشرون": 20,
}  # fmt: skip
_AR_ORD_ALT = "|".join(sorted(map(re.escape, AR_ORDINALS), key=len, reverse=True))
ARTICLE_AR = re.compile(
    rf"^الفصل\s*(?P<num>\d+|{_AR_ORD_ALT})"
    r"(?:\s*(?P<suffix>مكرر))?"
    r"\s*(?P<new>\((?:جديد|جديدة)\))?"
    r"\s*(?=[-–—:.]|$)",
    re.M,
)
ANNEX = re.compile(
    r"^(?:ANNEXE|Annexe|ملحق)(?:\s*(?:N°|n°|عدد)?\s*(?P<num>[0-9]+|[IVX]+)\b)?(?=[^\n]{0,120}$)",
    re.M,
)

TokenCounter = Callable[[str], int]


def estimate_tokens(text: str) -> int:
    """Estimation prudente pour le tokenizer XLM-R de bge-m3 (~3 caractères par token)."""
    return math.ceil(len(text) / 3)


@dataclass(frozen=True)
class Section:
    article: str  # « 1 », « 10bis », « preambule », « annexe-2 »
    label: str
    start: int
    end: int


def _article_number(raw: str) -> int:
    raw = re.sub(r"\s+", " ", raw.strip()).lower()
    if raw in {"premier", "1er", "1 er"}:
        return 1
    if raw.isdigit():
        return int(raw)
    return AR_ORDINALS.get(raw, 0)


def find_sections(text: str, lang: Lang) -> list[Section]:
    """Repère les articles (et annexes) d'un texte et renvoie les intervalles de chaque partie."""
    pattern = ARTICLE_AR if lang == "ar" else ARTICLE_FR
    heads: list[tuple[int, str, str]] = []
    last = 0
    for m in pattern.finditer(text):
        if m.group("new"):
            continue  # article cité par un texte modificatif
        num = _article_number(m.group("num"))
        suffix = (m.group("suffix") or "").lower()
        if num < last:
            continue  # renvoi à un article précédent, pas un titre
        last = num
        key = f"{num}{'bis' if suffix == 'مكرر' else suffix}"
        label = (
            f"الفصل {num}{' مكرر' if suffix else ''}"
            if lang == "ar"
            else f"Article {num}{' ' + suffix if suffix else ''}"
        )
        heads.append((m.start(), key, label))
    for m in ANNEX.finditer(text):
        if not heads or m.start() > heads[-1][0]:  # annexes : après le dernier article
            annex = m.group("num") or ""
            heads.append((m.start(), f"annexe-{annex}".rstrip("-").lower(), f"Annexe {annex}".strip()))
    heads.sort()

    sections: list[Section] = []
    first = heads[0][0] if heads else len(text)
    if text[:first].strip():
        sections.append(Section("preambule", "الديباجة" if lang == "ar" else "Préambule", 0, first))
    for i, (start, key, label) in enumerate(heads):
        end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
        sections.append(Section(key, label, start, end))
    return sections


def _split_long(text: str, max_tokens: int, overlap_tokens: int, count: TokenCounter) -> list[str]:
    """Coupe un texte trop long par paragraphes, puis phrases, avec recouvrement."""
    if count(text) <= max_tokens:
        return [text]
    units: list[str] = []
    for para in (p.strip() for p in text.split("\n")):
        if not para:
            continue
        if count(para) <= max_tokens:
            units.append(para)
            continue
        sentences = re.split(r"(?<=[.;:!?؟؛])\s+", para)
        for sent in sentences:
            words = sent.split()
            buf: list[str] = []
            for w in words:  # phrase géante (tableau) : coupe par mots
                if buf and count(" ".join([*buf, w])) > max_tokens:
                    units.append(" ".join(buf))
                    buf = []
                buf.append(w)
            if buf:
                units.append(" ".join(buf))

    parts: list[str] = []
    current: list[str] = []
    for unit in units:
        if current and count("\n".join([*current, unit])) > max_tokens:
            parts.append("\n".join(current))
            tail = _tail(parts[-1], overlap_tokens, count)
            current = [tail] if tail else []
        current.append(unit)
    if current:
        parts.append("\n".join(current))
    return parts


def _tail(text: str, overlap_tokens: int, count: TokenCounter) -> str:
    words = text.split()
    tail: list[str] = []
    for w in reversed(words):
        if count(" ".join([w, *tail])) > overlap_tokens:
            break
        tail.insert(0, w)
    return " ".join(tail)


def make_chunk_id(doc_id: str, article_key: str, part: int) -> str:
    """Identifiant stable : relancer l'ingestion met à jour les points au lieu de les dupliquer."""
    return str(uuid.uuid5(CHUNK_NAMESPACE, f"{doc_id}#{article_key}#{part}"))


def chunk_document(
    doc: DocumentMeta,
    pages: list[tuple[int, str]],
    max_tokens: int = 512,
    overlap_tokens: int = 64,
    count: TokenCounter = estimate_tokens,
) -> list[ChunkRecord]:
    """Découpe un document (liste de ``(numéro de page, texte nettoyé)``) en chunks validés."""
    offsets: list[int] = []
    page_numbers: list[int] = []
    pieces: list[str] = []
    pos = 0
    for number, text in pages:
        offsets.append(pos)
        page_numbers.append(number)
        pieces.append(text)
        pos += len(text) + 2
    full = "\n\n".join(pieces)

    def page_at(offset: int) -> int:
        return page_numbers[max(0, bisect.bisect_right(offsets, offset) - 1)]

    chunks: list[ChunkRecord] = []
    seen: dict[str, int] = {}
    for section in find_sections(full, doc.lang):
        body = full[section.start : section.end].strip()
        if not body:
            continue
        occurrence = seen.get(section.article, 0)
        seen[section.article] = occurrence + 1
        key = section.article if occurrence == 0 else f"{section.article}~{occurrence}"
        parent_id = f"{doc.doc_id}#art{key}"
        header = f"{doc.source} — {section.label}"
        if doc.title and doc.title != doc.source:
            header += f" — {doc.title}"
        budget = max(64, max_tokens - count(header) - 1)  # l'en-tête est encodé avec le texte
        parts = _split_long(body, budget, overlap_tokens, count)
        span = max(1, section.end - section.start)
        for i, part in enumerate(parts):
            # page approchée par la position relative du morceau dans l'article
            start = section.start + span * i // len(parts)
            stop = section.start + span * (i + 1) // len(parts) - 1
            page, page_end = page_at(start), page_at(max(start, stop))
            chunks.append(
                ChunkRecord(
                    chunk_id=make_chunk_id(doc.doc_id, key, i),
                    doc_id=doc.doc_id,
                    source=doc.source,
                    title=doc.title,
                    category=doc.category,
                    lang=doc.lang,
                    article=section.article,
                    article_label=section.label,
                    page=page,
                    page_end=max(page, page_end),
                    parent_id=parent_id,
                    part=i,
                    n_parts=len(parts),
                    chunk_index=len(chunks),
                    date=doc.date,
                    status=doc.status,
                    access_level=doc.access_level,
                    url=doc.url,
                    header=header,
                    content=part,
                    content_search=search_normalize(f"{header}\n{part}"),
                )
            )
    return chunks
