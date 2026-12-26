"""Reranker cross-encoder multilingue (``BAAI/bge-reranker-v2-m3``) et variante sans reranking."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from app.core.config import Settings


class Reranker(Protocol):
    name: str
    enabled: bool

    def score(self, query: str, passages: Sequence[str]) -> list[float]: ...


def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


class NoReranker:
    """Garde l'ordre de la fusion RRF (ablation « hybride sans reranker »)."""

    name = "none"
    enabled = False

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        return [1.0 / (i + 1) for i in range(len(passages))]


class BgeReranker:
    """Le ``bge-reranker-base`` du template ne couvre pas l'arabe : on prend v2-m3."""

    enabled = True

    def __init__(
        self,
        model_name: str = "BAAI/bge-reranker-v2-m3",
        device: str = "cpu",
        max_length: int = 512,
    ) -> None:
        from sentence_transformers import CrossEncoder

        self.name = model_name
        self._model: Any = CrossEncoder(model_name, max_length=max_length, device=device)

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        logits = self._model.predict([(query, p) for p in passages], batch_size=16, show_progress_bar=False)
        return [sigmoid(float(x)) for x in logits]


def build_reranker(settings: Settings) -> Reranker:
    if settings.reranker_backend == "none":
        return NoReranker()
    return BgeReranker(settings.reranker_model, settings.embedding_device)
