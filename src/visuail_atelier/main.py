"""Application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .clock import Clock, utcnow
from .config import Settings, load_settings
from .db import Database


def create_app(settings: Settings | None = None, clock: Clock = utcnow) -> FastAPI:
    """Build the FastAPI app. Without arguments, settings come from the environment."""
    settings = settings or load_settings()
    db = Database(settings.data_dir / "atelier.db")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db.migrate()
        yield

    app = FastAPI(
        title="Visu.AI.l Atelier",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.clock = clock
    app.state.db = db

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app
