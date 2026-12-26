"""Écriture dans Qdrant : création de la collection, index de payload, upsert par lots."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from qdrant_client import AsyncQdrantClient, models

from app.ingestion.models import ChunkRecord

logger = logging.getLogger(__name__)

# Créés AVANT l'upload : indexer après coup force Qdrant à tout reconstruire.
PAYLOAD_INDEXES: dict[str, models.PayloadSchemaType] = {
    "lang": models.PayloadSchemaType.KEYWORD,
    "status": models.PayloadSchemaType.KEYWORD,
    "access_level": models.PayloadSchemaType.KEYWORD,
    "doc_id": models.PayloadSchemaType.KEYWORD,
    "category": models.PayloadSchemaType.KEYWORD,
    "parent_id": models.PayloadSchemaType.KEYWORD,
}


async def ensure_collection(client: AsyncQdrantClient, name: str, dim: int, recreate: bool = False) -> bool:
    """Crée la collection (cosinus, HNSW m=16, ef_construct=100). Renvoie True si créée."""
    exists = await client.collection_exists(name)
    if exists and recreate:
        logger.info("suppression de la collection %s (--recreate)", name)
        await client.delete_collection(name)
        exists = False
    if exists:
        info = await client.get_collection(name)
        vectors = info.config.params.vectors
        size = vectors.size if isinstance(vectors, models.VectorParams) else None
        if size is not None and size != dim:
            raise ValueError(
                f"la collection {name} a des vecteurs de taille {size}, le modèle en produit {dim} : "
                "relancer avec --recreate"
            )
        return False
    await client.create_collection(
        collection_name=name,
        vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE),
        hnsw_config=models.HnswConfigDiff(m=16, ef_construct=100),
    )
    for field, schema in PAYLOAD_INDEXES.items():
        await client.create_payload_index(name, field_name=field, field_schema=schema)
    return True


async def upsert_chunks(
    client: AsyncQdrantClient,
    name: str,
    chunks: Sequence[ChunkRecord],
    vectors: Sequence[Sequence[float]],
    batch_size: int = 64,
) -> int:
    if len(chunks) != len(vectors):
        raise ValueError("autant de vecteurs que de chunks attendus")
    for start in range(0, len(chunks), batch_size):
        points = [
            models.PointStruct(id=c.chunk_id, vector=list(v), payload=c.payload())
            for c, v in zip(
                chunks[start : start + batch_size], vectors[start : start + batch_size], strict=True
            )
        ]
        await client.upsert(collection_name=name, points=points, wait=True)
    return len(chunks)


async def delete_stale(client: AsyncQdrantClient, name: str, doc_ids: set[str], keep: set[str]) -> int:
    """Supprime les anciens points des documents ré-ingérés qui n'existent plus."""
    stale: list[models.ExtendedPointId] = []
    for doc_id in sorted(doc_ids):
        offset: models.ExtendedPointId | None = None
        while True:
            points, offset = await client.scroll(
                name,
                scroll_filter=models.Filter(
                    must=[models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))]
                ),
                limit=256,
                offset=offset,
                with_payload=False,
                with_vectors=False,
            )
            stale.extend(p.id for p in points if str(p.id) not in keep)
            if offset is None:
                break
    if stale:
        await client.delete(name, points_selector=models.PointIdsList(points=stale), wait=True)
    return len(stale)


async def count_points(client: AsyncQdrantClient, name: str) -> int:
    result = await client.count(name, exact=True)
    return int(result.count)
