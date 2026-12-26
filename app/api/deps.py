"""Dépendances FastAPI : moteur, base de données, configuration (stockés dans ``app.state``)."""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppError
from app.core.config import Settings
from app.ingestion.models import AccessLevel
from app.models.db import Database
from app.services.retriever import Retriever


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_retriever(request: Request) -> Retriever:
    retriever: Retriever | None = getattr(request.app.state, "retriever", None)
    if retriever is None:
        raise AppError(503, "models_not_loaded", "Les modèles de recherche ne sont pas encore chargés.")
    return retriever


def get_db(request: Request) -> Database:
    db: Database = request.app.state.db
    return db


async def get_session(db: Annotated[Database, Depends(get_db)]) -> AsyncIterator[AsyncSession]:
    async with db.sessions() as session:
        yield session


def get_access_levels(
    request: Request, x_api_key: Annotated[str | None, Header()] = None
) -> list[AccessLevel]:
    """Niveaux autorisés, décidés par le serveur : le client ne peut que les restreindre."""
    expected = get_settings_dep(request).internal_api_key
    if expected and x_api_key and secrets.compare_digest(x_api_key.encode(), expected.encode()):
        return ["public", "interne"]
    return ["public"]


RetrieverDep = Annotated[Retriever, Depends(get_retriever)]
DatabaseDep = Annotated[Database, Depends(get_db)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
AccessDep = Annotated[list[AccessLevel], Depends(get_access_levels)]
