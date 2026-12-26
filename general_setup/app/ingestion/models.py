"""Modèles validés du pipeline d'ingestion (contrat A → B : payload Qdrant)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Lang = Literal["fr", "ar"]
Status = Literal["en_vigueur", "abroge"]
AccessLevel = Literal["public", "interne"]
DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"


class DocumentMeta(BaseModel):
    """Un texte réglementaire (une ligne du manifeste, ou un texte extrait du recueil BCT)."""

    model_config = ConfigDict(frozen=True)

    doc_id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]*$", max_length=120)
    title: str = Field(min_length=1)
    source: str = Field(min_length=1, description="Libellé court affiché : « Circulaire BCT n° 2023-02 »")
    category: str = Field(min_length=1)
    lang: Lang
    date: str | None = Field(default=None, pattern=DATE_PATTERN)
    status: Status = "en_vigueur"
    access_level: AccessLevel = "public"
    url: str | None = None
    number: str | None = None


class ChunkRecord(BaseModel):
    """Un passage indexé. ``payload()`` donne exactement ce qui est stocké dans Qdrant."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str = Field(min_length=8)
    doc_id: str
    source: str
    title: str
    category: str
    lang: Lang
    article: str = Field(description="Numéro normalisé : « 1 », « 10bis », « preambule », « annexe-2 »")
    article_label: str
    page: int = Field(ge=1)
    page_end: int = Field(ge=1)
    parent_id: str
    part: int = Field(ge=0)
    n_parts: int = Field(ge=1)
    chunk_index: int = Field(ge=0, description="Position du chunk dans le document")
    date: str | None = Field(default=None, pattern=DATE_PATTERN)
    status: Status
    access_level: AccessLevel
    url: str | None = None
    header: str
    content: str = Field(min_length=1)
    content_search: str = Field(min_length=1)

    @property
    def text_to_embed(self) -> str:
        """En-tête contextuel + contenu : le titre du texte aide la recherche dense."""
        return f"{self.header}\n{self.content}"

    def payload(self) -> dict[str, Any]:
        return self.model_dump(exclude={"content_search"})
