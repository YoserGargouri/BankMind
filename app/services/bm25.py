"""Recherche lexicale BM25, un index par langue.

* Français : normalisation, mots vides, racinisation Snowball.
* Arabe : normalisation du module A (alef, ya, ta marbuta, diacritiques, chiffres),
  mots vides, racinisation légère (préfixes « و/ب/ك/ف + ال », quelques suffixes).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import snowballstemmer
from rank_bm25 import BM25Okapi

from app.ingestion.models import ChunkRecord, Lang
from app.ingestion.normalize import normalize_arabic, search_normalize
from app.schemas.search import SearchFilters

FR_STOPWORDS = frozenset(
    [
        "a",
        "afin",
        "ai",
        "au",
        "aux",
        "avec",
        "ce",
        "ces",
        "cet",
        "cette",
        "d",
        "dans",
        "de",
        "des",
        "du",
        "elle",
        "en",
        "est",
        "et",
        "être",
        "il",
        "ils",
        "la",
        "le",
        "les",
        "leur",
        "leurs",
        "lui",
        "l",
        "m",
        "mais",
        "me",
        "même",
        "n",
        "ne",
        "ni",
        "nos",
        "notre",
        "nous",
        "on",
        "ou",
        "où",
        "par",
        "pas",
        "pour",
        "qu",
        "que",
        "qui",
        "s",
        "sa",
        "se",
        "ses",
        "si",
        "son",
        "sont",
        "sur",
        "ta",
        "te",
        "tes",
        "toi",
        "ton",
        "tous",
        "tout",
        "toute",
        "toutes",
        "un",
        "une",
        "vos",
        "votre",
        "vous",
        "y",
        "à",
        "été",
        "sera",
        "seront",
        "doit",
        "doivent",
        "peut",
        "peuvent",
        "ainsi",
        "selon",
        "lors",
        "dont",
        "quel",
        "quelle",
        "quels",
        "quelles",
        "est-ce",
        "comme",
        "entre",
        "tel",
        "telle",
        "cas",
        "fait",
    ]
)
AR_STOPWORDS = frozenset(
    normalize_arabic(w)
    for w in [
        "في",
        "من",
        "على",
        "إلى",
        "عن",
        "مع",
        "أو",
        "أن",
        "إن",
        "كان",
        "كانت",
        "هذا",
        "هذه",
        "ذلك",
        "تلك",
        "التي",
        "الذي",
        "الذين",
        "ما",
        "لا",
        "لم",
        "لن",
        "قد",
        "ثم",
        "كل",
        "بعض",
        "عند",
        "حيث",
        "بين",
        "أي",
        "هو",
        "هي",
        "هم",
        "كما",
        "وفق",
        "حسب",
        "ضمن",
        "لدى",
        "منذ",
        "إذا",
        "و",
        "ب",
        "ل",
        "ك",
        "ف",
        "ما",
        "هل",
    ]
)
_AR_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال", "و")
_AR_SUFFIXES = ("ات", "ون", "ين", "ان", "ها", "هم", "يه", "ه", "ي")
_TOKEN = re.compile(r"\d+(?:[-/]\d+)+|\w+")
_FR_STEMMER = snowballstemmer.stemmer("french")


def light_stem_ar(word: str) -> str:
    for prefix in _AR_PREFIXES:
        if word.startswith(prefix) and len(word) - len(prefix) >= 3:
            word = word[len(prefix) :]
            break
    for suffix in _AR_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def tokenize(text: str, lang: Lang) -> list[str]:
    """Tokens BM25. Les références (« 2016-48 ») sont gardées entières et en morceaux."""
    tokens: list[str] = []
    for tok in _TOKEN.findall(search_normalize(text)):
        if "-" in tok or "/" in tok:
            tokens.append(tok)
            tokens.extend(re.split(r"[-/]", tok))
            continue
        if lang == "fr":
            if tok in FR_STOPWORDS or (len(tok) < 2 and not tok.isdigit()):
                continue
            tokens.append(_FR_STEMMER.stemWord(tok) if tok.isalpha() else tok)
        else:
            if tok in AR_STOPWORDS or (len(tok) < 2 and not tok.isdigit()):
                continue
            tokens.append(light_stem_ar(tok))
    return tokens


@dataclass
class _LangIndex:
    ids: list[str]
    meta: list[tuple[str, str, str, str]]  # status, access_level, category, doc_id
    bm25: BM25Okapi | None


def _matches(meta: tuple[str, str, str, str], flt: SearchFilters | None) -> bool:
    if flt is None:
        return True
    status, access, category, doc_id = meta
    return (
        (flt.status is None or status == flt.status)
        and access in flt.access_levels
        and (flt.category is None or category == flt.category)
        and (flt.doc_id is None or doc_id == flt.doc_id)
    )


def bm25_allows(chunk: ChunkRecord, flt: SearchFilters | None) -> bool:
    """Même règle de filtrage que l'index, pour un chunk pris hors index."""
    if flt is not None and flt.lang is not None and chunk.lang != flt.lang:
        return False
    return _matches((chunk.status, chunk.access_level, chunk.category, chunk.doc_id), flt)


class BM25Index:
    """Index BM25 en mémoire, reconstruit à partir de ``chunks.jsonl`` au démarrage."""

    def __init__(self, chunks: Iterable[ChunkRecord], k1: float = 1.5, b: float = 0.75) -> None:
        self.store: dict[str, ChunkRecord] = {}
        grouped: dict[Lang, list[ChunkRecord]] = {"fr": [], "ar": []}
        for chunk in chunks:
            self.store[chunk.chunk_id] = chunk
            grouped[chunk.lang].append(chunk)
        self._indexes: dict[Lang, _LangIndex] = {}
        for lang, items in grouped.items():
            corpus = [tokenize(c.content_search, lang) for c in items]
            bm25 = BM25Okapi(corpus, k1=k1, b=b) if items else None
            self._indexes[lang] = _LangIndex(
                ids=[c.chunk_id for c in items],
                meta=[(c.status, c.access_level, c.category, c.doc_id) for c in items],
                bm25=bm25,
            )

    @classmethod
    def from_jsonl(cls, path: Path) -> BM25Index:
        if not path.exists():
            return cls([])
        with path.open(encoding="utf-8") as fh:
            return cls(ChunkRecord.model_validate_json(line) for line in fh if line.strip())

    def __len__(self) -> int:
        return len(self.store)

    def size(self, lang: Lang) -> int:
        return len(self._indexes[lang].ids)

    def get(self, chunk_id: str) -> ChunkRecord | None:
        return self.store.get(chunk_id)

    def search(
        self, query: str, lang: Lang, top_n: int = 20, flt: SearchFilters | None = None
    ) -> list[tuple[str, float]]:
        index = self._indexes[lang]
        tokens = tokenize(query, lang)
        if index.bm25 is None or not tokens:
            return []
        scores: np.ndarray = index.bm25.get_scores(tokens)
        order = np.argsort(-scores)
        results: list[tuple[str, float]] = []
        for i in order:
            score = float(scores[i])
            if score <= 0:
                break
            if _matches(index.meta[i], flt):
                results.append((index.ids[i], score))
                if len(results) >= top_n:
                    break
        return results


def query_languages(query_lang: Lang, flt: SearchFilters | None) -> Sequence[Lang]:
    """BM25 cherche dans la langue de la question (ou celle imposée par le filtre)."""
    if flt is not None and flt.lang is not None:
        return (flt.lang,)
    return (query_lang,)
