"""Lecture des métadonnées dans l'en-tête d'un texte : type, numéro, date, objet."""

from __future__ import annotations

import re
import unicodedata

FR_MONTHS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}  # fmt: skip
# Mois utilisés en Tunisie (et formes du Machrek par sécurité)
AR_MONTHS = {
    "جانفي": 1, "فيفري": 2, "مارس": 3, "أفريل": 4, "افريل": 4, "ماي": 5, "جوان": 6,
    "جويلية": 7, "أوت": 8, "اوت": 8, "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10,
    "نوفمبر": 11, "ديسمبر": 12, "يناير": 1, "فبراير": 2, "أبريل": 4, "مايو": 5,
    "يونيو": 6, "يوليو": 7, "أغسطس": 8,
}  # fmt: skip

KINDS: dict[str, tuple[str, str]] = {
    # mot-clé (sans accents, minuscules) → (catégorie, libellé)
    "loi": ("loi", "Loi"),
    "decret": ("decret", "Décret"),
    "circulaire": ("circulaire", "Circulaire BCT"),
    "decision": ("decision", "Décision"),
    "arrete": ("arrete", "Arrêté"),
    "note": ("note", "Note BCT"),
}


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def parse_fr_date(text: str) -> str | None:
    """« 17 DECEMBRE 1991 », « 1er février 2017 » → ``1991-12-17``."""
    plain = strip_accents(text).lower()
    months = "|".join(FR_MONTHS)
    m = re.search(rf"\b(\d{{1,2}}|1\s*er)\s+({months})\s+(\d{{4}})", plain)
    if not m:
        return None
    day = 1 if "er" in m.group(1) else int(m.group(1))
    return f"{int(m.group(3)):04d}-{FR_MONTHS[m.group(2)]:02d}-{day:02d}"


def parse_ar_date(text: str) -> str | None:
    """« مؤرخ في 19 مارس 2020 » → ``2020-03-19``."""
    months = "|".join(sorted(AR_MONTHS, key=len, reverse=True))
    m = re.search(rf"(\d{{1,2}})\s*({months})\s*(\d{{4}})", text)
    if not m:
        m2 = re.search(rf"غر[ّ]?ة\s*({months})\s*(\d{{4}})", text)  # « غرة » = le 1er
        if not m2:
            return None
        return f"{int(m2.group(2)):04d}-{AR_MONTHS[m2.group(1)]:02d}-01"
    return f"{int(m.group(3)):04d}-{AR_MONTHS[m.group(2)]:02d}-{int(m.group(1)):02d}"


def parse_number(text: str) -> str | None:
    """« N° 2018 -16 », « n°87-47 » → ``2018-16`` / ``87-47``."""
    m = re.search(r"\bn\s*[°º]\s*(\d{2,4})\s*[-–]\s*(\d{1,4})", text, re.I)
    if not m:
        return None
    return f"{m.group(1)}-{int(m.group(2)):02d}" if len(m.group(1)) == 4 else f"{m.group(1)}-{m.group(2)}"


def parse_ar_number(text: str) -> str | None:
    """« عدد 6 لسنة 2020 » → ``2020-06``."""
    m = re.search(r"عدد\s*(\d{1,4})\s*لسنة\s*(\d{4})", text)
    return f"{m.group(2)}-{int(m.group(1)):02d}" if m else None


def parse_kind(text: str) -> tuple[str, str] | None:
    words = strip_accents(text).lower().split()
    first = next((w for w in words if w.isalpha()), "")
    return KINDS.get(first)


def parse_objet(text: str) -> str | None:
    """Ligne « Objet : … » (FR) ou « الموضوع : … » (AR), jusqu'à la fin de phrase."""
    m = re.search(r"(?:objet|OBJET|Objet)\s*:?\s*(.+?)(?:\.\s|\.$|\n\s*\n|Le Gouverneur|$)", text, re.S)
    if not m:
        m = re.search(r"الموضوع\s*:?\s*(.+?)(?:\.|\n|$)", text)
    if not m:  # « CIRCULAIRE … N°2014-14 RELATIVE AU RATIO DE LIQUIDITE »
        m = re.search(
            r"\b((?:RELATIVE|Relative|relative)\s+(?:AUX?|A LA|À LA|au|aux|à la)\s.+?)"
            r"(?:\n\s*\n|Le Gouverneur|$)",
            text,
            re.S,
        )
    if not m:
        return None
    objet = re.sub(r"\s+", " ", m.group(1)).strip(" :.-")
    if objet.isupper():
        objet = objet.capitalize()
    return objet[:240] or None


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", strip_accents(text).lower()).strip("-")
