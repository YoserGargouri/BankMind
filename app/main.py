"""Application FastAPI. Lancement : ``uvicorn app.main:app --reload``."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.errors import install_error_handlers
from app.api.routes import chunks, health, history, search
from app.core.config import Settings, get_settings
from app.core.logging import log_event, setup_logging
from app.models.db import Database
from app.services.factory import build_retriever
from app.services.retriever import Retriever

logger = logging.getLogger("bankmind")


def create_app(
    settings: Settings | None = None, retriever: Retriever | None = None, db: Database | None = None
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        setup_logging(settings.log_level)
        app.state.db = db or Database(settings.database_url)
        try:
            await app.state.db.create_all()
        except Exception:
            logger.warning("base de données indisponible au démarrage : historique désactivé", exc_info=True)
        app.state.retriever = retriever
        if retriever is None and settings.load_models_on_startup:
            start = time.perf_counter()
            # bge-m3 + reranker : plusieurs secondes, hors de la boucle d'événements
            app.state.retriever = await asyncio.to_thread(build_retriever, settings)
            log_event(logger, "models_loaded", seconds=round(time.perf_counter() - start, 1))
        yield
        if app.state.retriever is not None:
            await app.state.retriever.client.close()
        await app.state.db.dispose()

    app = FastAPI(
        title="BankMind API",
        version=__version__,
        description="Recherche réglementaire bancaire tunisienne en français et en arabe (sans LLM).",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        response = await call_next(request)
        response.headers["x-request-id"] = rid
        return response

    install_error_handlers(app)
    for module in (search, chunks, history, health):
        app.include_router(module.router)
    return app


app = create_app()
