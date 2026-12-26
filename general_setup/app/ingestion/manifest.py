"""Lecture et validation de ``data/manifest.csv`` : la liste unique des documents du corpus."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.ingestion.models import DATE_PATTERN, AccessLevel, DocumentMeta, Lang, Status

MANIFEST_COLUMNS = [
    "doc_id",
    "title",
    "source",
    "category",
    "lang",
    "date",
    "status",
    "access_level",
    "number",
    "extraction",
    "split",
    "source_type",
    "url",
    "file",
    "sha256",
    "notes",
]


class ManifestRow(BaseModel):
    doc_id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]*$")
    title: str = Field(min_length=1)
    source: str = Field(min_length=1)
    category: str
    lang: Lang
    date: str | None = Field(default=None, pattern=DATE_PATTERN)
    status: Status = "en_vigueur"
    access_level: AccessLevel = "public"
    number: str | None = None
    extraction: Literal["text", "ocr", "auto"] = "auto"
    split: Literal["none", "compendium"] = "none"
    source_type: Literal["official", "mirror", "synthetic", "unknown"] = "unknown"
    url: str | None = None
    file: str
    sha256: str | None = None
    notes: str | None = None

    @field_validator("*", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if isinstance(value, str) and value.strip() == "" else value

    def to_meta(self) -> DocumentMeta:
        return DocumentMeta(
            doc_id=self.doc_id,
            title=self.title,
            source=self.source,
            category=self.category,
            lang=self.lang,
            date=self.date,
            status=self.status,
            access_level=self.access_level,
            url=self.url,
            number=self.number,
        )


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_manifest(path: Path) -> list[ManifestRow]:
    """Lit le manifeste et vérifie l'unicité des ``doc_id``."""
    with path.open(encoding="utf-8", newline="") as fh:
        rows = [ManifestRow.model_validate(r) for r in csv.DictReader(fh)]
    ids = [r.doc_id for r in rows]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError(f"doc_id en double dans {path.name} : {', '.join(duplicates)}")
    return rows


def write_manifest(path: Path, rows: list[ManifestRow]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_COLUMNS)
        writer.writeheader()
        for row in rows:
            data = row.model_dump()
            writer.writerow({k: "" if data[k] is None else data[k] for k in MANIFEST_COLUMNS})
