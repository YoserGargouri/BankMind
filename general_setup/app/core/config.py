"""Configuration centralisée, lue depuis les variables d'environnement et le fichier .env."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Base relationnelle (journal d'audit des recherches)
    database_url: str = "sqlite+aiosqlite:///./bankmind.db"

    # Qdrant
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None
    qdrant_collection: str = "bankmind_chunks"

    # Modèles
    embedding_backend: Literal["bge-m3", "hash"] = "bge-m3"
    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = 1024
    embedding_device: str = "cpu"
    embedding_batch_size: int = 16
    reranker_backend: Literal["bge", "none"] = "bge"
    reranker_model: str = "BAAI/bge-reranker-v2-m3"

    # Recherche
    retrieval_top_n: int = Field(default=20, ge=1, le=100)
    rrf_k: int = Field(default=60, ge=1)
    bm25_index_path: Path = ROOT_DIR / "data" / "bm25" / "index.pkl"
    chunks_path: Path = ROOT_DIR / "data" / "processed" / "chunks.jsonl"

    # Découpage
    chunk_max_tokens: int = 512
    chunk_overlap_tokens: int = 64

    # API
    # clé qui donne accès aux documents internes ; non définie = API publique uniquement
    internal_api_key: str | None = None
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    log_level: str = "INFO"
    load_models_on_startup: bool = True

    @field_validator("bm25_index_path", "chunks_path")
    @classmethod
    def _from_root(cls, value: Path) -> Path:
        # .env donne des chemins relatifs : ils partent de la racine du dépôt
        return ROOT_DIR / value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            if value.strip().startswith("["):
                return json.loads(value)
            return [v.strip() for v in value.split(",") if v.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
