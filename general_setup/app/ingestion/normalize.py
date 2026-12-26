"""Nettoyage et normalisation du texte français et arabe.

Deux versions du texte sont produites pour chaque chunk :

* ``display_clean`` : ce que l'utilisateur lit (NFKC + espaces) ;
* ``search_normalize`` : ce que l'index BM25 compare. La même fonction est appliquée
  aux questions des utilisateurs (module B), sinon les deux orthographes divergent.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

Lang = Literal["fr", "ar"]

ARABIC_LETTER = r"\u0621-\u063A\u0641-\u064A\u0671-\u06D3"
_ARABIC_CHAR = re.compile(f"[{ARABIC_LETTER}]")
_LATIN_CHAR = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœ]")

# Diacritiques (harakat, shadda, sukun, alef suscrit) et tatweel
_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_TATWEEL = "\u0640"
_ALEF_VARIANTS = re.compile(r"[\u0622\u0623\u0625\u0671]")  # آ أ إ ٱ → ا
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

# Caractères invisibles fréquents dans les PDF
_INVISIBLE = re.compile(r"[\u00AD\u200B-\u200F\u202A-\u202E\u2060-\u2064\uFEFF]")
_SPACES = re.compile(r"[ \t\u00A0\u2000-\u200A\u202F\u205F\u3000]+")
_HYPHEN_BREAK = re.compile(r"([a-zà-öø-ÿœ])-\n([a-zà-öø-ÿœ])")  # césure française uniquement
_QUOTES = str.maketrans({"’": "'", "‘": "'", "`": "'", "´": "'"})


def detect_lang(text: str) -> Lang:
    """Langue majoritaire : plus de 50 % de lettres arabes → ``ar``."""
    arabic = len(_ARABIC_CHAR.findall(text))
    latin = len(_LATIN_CHAR.findall(text))
    if arabic + latin == 0:
        return "fr"
    return "ar" if arabic / (arabic + latin) > 0.5 else "fr"


def arabic_ratio(text: str) -> float:
    arabic = len(_ARABIC_CHAR.findall(text))
    letters = sum(1 for c in text if c.isalpha())
    return arabic / letters if letters else 0.0


_LTR_RUN = re.compile(r"[0-9A-Za-z][0-9A-Za-z.,/%:-]*")
_AR_WORD = re.compile(f"[{ARABIC_LETTER}]{{3,}}")


def _looks_reversed(line: str) -> bool:
    """Une ligne arabe rendue à l'envers a des mots qui finissent par « لا » (ال inversé)."""
    words: list[str] = _AR_WORD.findall(line)
    forward = sum(int(w.startswith("ال")) + int(w.endswith(("ة", "ى"))) for w in words)
    backward = sum(int(w.endswith("لا")) + int(w.startswith(("ة", "ى"))) for w in words)
    return backward >= 2 and backward > forward


def unreverse_line(line: str) -> str:
    """Remet à l'endroit une ligne dont Tesseract a inversé les lettres.

    Les segments séparés par des nombres restent dans le bon ordre ; seules les
    lettres de chaque segment arabe sont inversées : ``ىلعو47ةنسل`` → ``وعلى 47 لسنة``.
    """
    parts: list[str] = []
    last = 0
    for m in _LTR_RUN.finditer(line):
        parts.append(line[last : m.start()][::-1].strip())
        parts.append(m.group(0))
        last = m.end()
    parts.append(line[last:][::-1].strip())
    return " ".join(p for p in parts if p)


def fix_arabic_ocr(text: str) -> str:
    """Répare les défauts typiques de Tesseract ``ara`` sur les circulaires de la BCT.

    * ligne entière à l'envers → remise à l'endroit ;
    * ``ا ل م ر ك ز ي`` (lettres séparées) → ``المركزي`` ;
    * ``المؤرّ خ`` (espace après une diacritique) → ``المؤرّخ`` ;
    * ``عدد47لسنة1987`` → ``عدد 47 لسنة 1987``.
    """
    text = "\n".join(unreverse_line(ln) if _looks_reversed(ln) else ln for ln in text.split("\n"))
    letter = f"[{ARABIC_LETTER}]"
    # 3 lettres isolées ou plus, séparées par une espace : on les recolle
    text = re.sub(
        f"(?<!\\S)({letter}(?: {letter}){{2,}})(?!\\S)",
        lambda m: m.group(1).replace(" ", ""),
        text,
    )
    text = re.sub(f"([\u064b-\u0652]) (?={letter})", r"\1", text)
    text = re.sub(f"({letter}[\u064b-\u0652]?)(\\d)", r"\1 \2", text)
    text = re.sub(f"(\\d)({letter})", r"\1 \2", text)
    return text


def display_clean(text: str) -> str:
    """Texte affiché : NFKC, invisibles retirés, césures recollées, espaces réduites."""
    text = unicodedata.normalize("NFKC", text)
    text = _INVISIBLE.sub("", text)
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    text = _SPACES.sub(" ", text)
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def normalize_arabic(text: str) -> str:
    """Règles de la normalisation arabe (ordre important)."""
    text = text.replace(_TATWEEL, "")
    text = _DIACRITICS.sub("", text)
    text = _ALEF_VARIANTS.sub("ا", text)
    text = text.replace("ى", "ي").replace("ة", "ه")
    return text


def search_normalize(text: str) -> str:
    """Texte indexé par BM25 et appliqué aux questions. Idempotent."""
    text = display_clean(text)
    text = normalize_arabic(text)
    text = text.translate(_DIGITS).translate(_QUOTES)
    return _SPACES.sub(" ", text.replace("\n", " ")).strip().lower()
