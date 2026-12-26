"""Encodeurs de texte : bge-m3 (réel) et un encodeur par hachage (tests, CI, démo hors ligne)."""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Protocol

from app.ingestion.normalize import search_normalize

if TYPE_CHECKING:
    from app.core.config import Settings


class Embedder(Protocol):
    name: str
    dim: int

    def encode(self, texts: Sequence[str]) -> list[list[float]]: ...


class HashEmbedder:
    """Sac de n-grammes de caractères haché dans ``dim`` dimensions, puis normalisé L2.

    Purement lexical (aucune recherche translingue) : il sert aux tests et à la CI, où
    l'on ne télécharge pas les 2,3 Go de bge-m3.
    """

    name = "hash"

    def __init__(self, dim: int = 1024, ngrams: tuple[int, ...] = (3, 4, 5)) -> None:
        self.dim = dim
        self.ngrams = ngrams

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for word in re.findall(r"\w+", search_normalize(text)):
            padded = f"#{word}#"
            for n in self.ngrams:
                for i in range(max(1, len(padded) - n + 1)):
                    h = hashlib.blake2b(padded[i : i + n].encode(), digest_size=8).digest()
                    idx = int.from_bytes(h[:4], "little") % self.dim
                    vec[idx] += 1.0 if h[4] & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]


class BgeM3Embedder:
    """``BAAI/bge-m3`` via sentence-transformers : 1024 dimensions, FR/AR et translingue."""

    def __init__(self, model_name: str = "BAAI/bge-m3", device: str = "cpu", batch_size: int = 16) -> None:
        from sentence_transformers import SentenceTransformer

        self.name = model_name
        self.batch_size = batch_size
        self._model: Any = SentenceTransformer(model_name, device=device)
        dim = self._model.get_sentence_embedding_dimension()
        if dim is None:
            raise ValueError(f"dimension inconnue pour le modèle {model_name}")
        self.dim = int(dim)

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = self._model.encode(
            list(texts),
            batch_size=self.batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [[float(x) for x in row] for row in vectors]


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedding_backend == "hash":
        return HashEmbedder(settings.embedding_dim)
    return BgeM3Embedder(settings.embedding_model, settings.embedding_device, settings.embedding_batch_size)
