"""Découpage du recueil « Réglementation bancaire » de la BCT en textes séparés.

Le recueil (≈ 680 pages) enchaîne lois, décrets et circulaires ; chaque texte commence
en haut d'une page par son intitulé (« LOI N°2016-48 DU 11 JUILLET 2016 … »). Chaque
texte devient un document à part, avec son propre numéro, sa date et ses articles. Les
textes déjà présents en fichier séparé dans le manifeste sont ignorés (pas de doublon).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from app.ingestion.metadata import KINDS, parse_fr_date, parse_kind, parse_number, parse_objet
from app.ingestion.models import DocumentMeta

logger = logging.getLogger(__name__)

_START = re.compile(
    r"^(?:LOI|Loi|D[ÉE]CRET|Décret|CIRCULAIRE|Circulaire|D[ÉE]CISION|Décision|ARR[ÊE]T[ÉE]|Arrêté|"
    r"NOTE AUX|Note aux)\b"
)
_UPPER_START = re.compile(r"^(?:LOI|D[ÉE]CRET|CIRCULAIRE|D[ÉE]CISION|ARR[ÊE]T[ÉE]|NOTE AUX)\b")
_NUMERIC = re.compile(r"^[\d\s.\-–]+$")


@dataclass
class SubDocument:
    meta: DocumentMeta
    pages: list[tuple[int, str]] = field(default_factory=list)


def _head(text: str, n: int = 3) -> str:
    """Intitulé en tête de page : les ``n`` premières lignes, prolongées jusqu'à la première
    ligne vide (les intitulés justifiés tiennent souvent sur un mot par ligne)."""
    lines = [ln.strip() for ln in text.splitlines()]
    while lines and (not lines[0] or _NUMERIC.match(lines[0])):
        lines.pop(0)
    head: list[str] = []
    for line in lines[:60]:
        if not line:
            if len(head) >= n:
                break
            continue
        head.append(line)
    return " ".join(head)[:600]


def _is_toc_page(text: str) -> bool:
    titles = sum(1 for ln in text.splitlines() if _START.match(ln.strip()) and parse_number(ln))
    return titles >= 4 or "SOMMAIRE" in text[:200]


def identity(category: str, number: str | None, date: str | None) -> tuple[str, str]:
    return category, number or date or "?"


_PREFIX = re.compile(
    r"^.*?\bN\s*[°º]\s*\d{2,4}\s*[-–]\s*\d+\s*"
    r"(?:DU\s+(?:\d{1,2}|1\s*ER)\s*\w+\s+\d{4}\s*\d?)?[,.]?\s*",
    re.I,
)


def _title_from_head(head: str) -> str:
    """Intitulé sans le type ni le numéro : « relative aux banques et aux établissements… »."""
    title = _PREFIX.sub("", head, count=1)
    title = re.split(
        r"\b(?:Article|ARTICLE)\s+(?:1|premier|PREMIER)|Au nom du peuple|Le Gouverneur|"
        r"Le Président|Le Ministre|Le ministre|La commission|Le conseil|Vu (?:la|le|les)\b|\s\d\s",
        title,
    )[0]
    title = re.sub(r"\s+", " ", title).strip(" ,.:-")
    if title.isupper():
        title = title.capitalize()
    return title or head


def _meta_for(parent: DocumentMeta, head: str) -> DocumentMeta | None:
    kind = parse_kind(head)
    if kind is None:
        return None
    category, label = kind
    number = parse_number(head)
    date = parse_fr_date(head)
    if number is None and date is None:
        return None
    objet = parse_objet(head) or _title_from_head(head)
    abrogated = re.search(r"\babrog[ée]", head, re.I) is not None
    source = f"{label} n° {number}" if number else f"{label} du {date}"
    doc_suffix = number or date or "x"
    return DocumentMeta(
        doc_id=f"{parent.doc_id}--{category}-{doc_suffix}".lower(),
        title=objet[:240],
        source=f"{source} (recueil BCT)",
        category=category,
        lang=parent.lang,
        date=date,
        status="abroge" if abrogated else parent.status,
        access_level=parent.access_level,
        url=parent.url,
        number=number,
    )


def split_compendium(
    parent: DocumentMeta,
    pages: list[tuple[int, str]],
    skip: set[tuple[str, str]] | None = None,
) -> list[SubDocument]:
    """Découpe les pages du recueil. ``skip`` : identités ``(catégorie, numéro)`` à ignorer."""
    skip = skip or set()
    docs: list[SubDocument] = []
    current: SubDocument | None = None
    current_id: tuple[str, str] | None = None
    started = False
    for number, text in pages:
        head = _head(text)
        is_start = bool(_START.match(head)) and not _is_toc_page(text)
        head = _head(text)
        if not started:
            # pages de garde et sommaire : jusqu'au premier intitulé en majuscules
            if not (is_start and _UPPER_START.match(head)):
                continue
            started = True
        if is_start:
            meta = _meta_for(parent, head)
            if meta is not None:
                ident = identity(meta.category, meta.number, meta.date)
                if ident != current_id:
                    current_id = ident
                    if ident in skip:
                        logger.info("recueil : %s déjà présent dans le manifeste, ignoré", meta.source)
                        current = None
                        continue
                    current = SubDocument(meta)
                    docs.append(current)
        if current is not None:
            current.pages.append((number, text))

    # deux textes du recueil peuvent partager un numéro : on rend les doc_id uniques
    seen: dict[str, int] = {}
    for doc in docs:
        n = seen.get(doc.meta.doc_id, 0)
        seen[doc.meta.doc_id] = n + 1
        if n:
            doc.meta = doc.meta.model_copy(update={"doc_id": f"{doc.meta.doc_id}-{n + 1}"})
    return docs


__all__ = ["KINDS", "SubDocument", "identity", "split_compendium"]
