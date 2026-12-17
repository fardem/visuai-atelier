"""Application factory."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import __version__
from .clock import Clock, utcnow
from .config import Settings, load_settings
from .db import Database
from .handover import ImageHandover, create_handover
from .i18n import Translator
from .jobs import JobService
from .reapi.client import ReapiClient
from .reapi.mcp import ReapiMcp
from .web import generate, inbox, pages, webtemp_routes
from .web.deps import STATIC_DIR, same_origin_middleware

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


def create_app(settings: Settings | None = None, clock: Clock = utcnow, reapi_client=None, mcp=None) -> FastAPI:
    """Build the FastAPI app. Without arguments, settings come from the environment.

    Generation needs REAPI_API_KEY; without it the app runs with projects and gallery only.
    """
    settings = settings or load_settings()
    db = Database(settings.data_dir / "atelier.db")
    handover = create_handover(settings, db, clock)
    owns_client = False
    has_key = bool(settings.reapi_api_key and settings.reapi_api_key.get_secret_value())
    if reapi_client is None and has_key:
        reapi_client = ReapiClient(settings.reapi_base_url, settings.reapi_api_key)
        owns_client = True
    if mcp is None and has_key:
        mcp = ReapiMcp(settings.reapi_mcp_url, settings.reapi_api_key)
    jobs = JobService(settings, db, handover, reapi_client, clock) if reapi_client is not None else None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db.migrate()
        handover.purge_expired()
        purger = asyncio.create_task(purge_loop(handover))
        workers: set[asyncio.Future] = app.state.workers
        if jobs is not None:
            workers.add(asyncio.ensure_future(asyncio.to_thread(jobs.resume_pending)))
        try:
            yield
        finally:
            purger.cancel()
            with suppress(asyncio.CancelledError):
                await purger
            if jobs is not None:
                jobs.stop()  # running jobs stop polling and are resumed at the next start
            if workers:
                await asyncio.wait(workers, timeout=10)
            if owns_client:
                reapi_client.close()
            if isinstance(mcp, ReapiMcp):
                mcp.close()

    app = FastAPI(
        title="Visu.AI.l Atelier",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.clock = clock
    app.state.db = db
    app.state.handover = handover
    app.state.jobs = jobs
    app.state.mcp = mcp
    app.state.balance_cache = {"at": None, "value": None}
    app.state.workers = set()  # job threads, awaited briefly on shutdown
    app.state.translator = Translator()

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    app.middleware("http")(webtemp_routes.access_log_middleware)
    app.middleware("http")(same_origin_middleware)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.include_router(webtemp_routes.router)
    app.include_router(pages.router)
    app.include_router(generate.router)
    app.include_router(inbox.router)
    return app
