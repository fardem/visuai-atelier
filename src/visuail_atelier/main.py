"""Application factory."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .clock import Clock, utcnow
from .config import Settings, load_settings
from .db import Database
from .handover import ImageHandover, create_handover
from .i18n import Translator
from .web import pages, webtemp_routes
from .web.deps import STATIC_DIR

PURGE_INTERVAL_SECONDS = 60
logger = logging.getLogger("visuail_atelier")


async def purge_loop(handover: ImageHandover) -> None:
    """Delete expired public copies once a minute until cancelled."""
    while True:
        await asyncio.sleep(PURGE_INTERVAL_SECONDS)
        try:
            await asyncio.to_thread(handover.purge_expired)
        except Exception:
            logger.exception("purging expired hand-over files failed")


def create_app(settings: Settings | None = None, clock: Clock = utcnow) -> FastAPI:
    """Build the FastAPI app. Without arguments, settings come from the environment."""
    settings = settings or load_settings()
    db = Database(settings.data_dir / "atelier.db")
    handover = create_handover(settings, db, clock)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db.migrate()
        handover.purge_expired()
        purger = asyncio.create_task(purge_loop(handover))
        try:
            yield
        finally:
            purger.cancel()
            with suppress(asyncio.CancelledError):
                await purger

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
    app.state.handover = handover
    app.state.translator = Translator()

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.middleware("http")(webtemp_routes.access_log_middleware)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.include_router(webtemp_routes.router)
    app.include_router(pages.router)
    return app
