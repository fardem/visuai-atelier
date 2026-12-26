"""Application factory."""

import asyncio
import logging
import os
import threading
from collections.abc import AsyncIterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress
from typing import Any

import anyio
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .clock import Clock, utcnow
from .config import Settings, load_settings
from .connections import CONNECTORS, Factory, close_quietly, connect_stored
from .db import Database
from .drafts import Drafts
from .handover import ImageHandover, create_handover
from .i18n import Translator
from .jobs import JobService
from .logs import start_logging
from .maintenance import housekeeping, prune_partials
from .overview import OverviewCache
from .presets import Presets, Snippets
from .project_use import ProjectRenamed
from .service_check import ServiceCheck
from .services import SERVICES, stop_waiting
from .users import UserStore
from .web import (auth, drafts, error_pages, frames, gallery_actions, generate, inbox, pages, presets, settings_page,
                  trash, two_factor, webtemp_routes)
from .web.auth import LoginThrottle, PendingLogins, auth_middleware, new_setup_code
from .web.deps import STATIC_DIR, page_headers_middleware, same_origin_middleware
from .web.deps import usable_services
from .web.generate import resume_jobs, run_in_worker

PURGE_INTERVAL_SECONDS = 60
HOUSEKEEPING_INTERVAL_SECONDS = 3600
LEFTOVERS_INTERVAL_SECONDS = 24 * 3600  # it reads every folder on the share
# With --timeout-graceful-shutdown in the Dockerfile below the 10 s after which Docker kills the app.
WORKER_WAIT_SECONDS = 4
JOB_THREADS = 32  # a job holds one until it ends, nearly always waiting for the service
PRICE_THREADS = 4  # per service
logger = logging.getLogger("visuai_atelier")


async def purge_loop(handover: ImageHandover) -> None:
    """Delete expired public copies once a minute until cancelled."""
    while True:
        await asyncio.sleep(PURGE_INTERVAL_SECONDS)
        try:
            await asyncio.to_thread(handover.purge_expired)
        except Exception:
            logger.exception("purging expired hand-over files failed")


async def housekeeping_loop(settings: Settings, db: Database, clock: Clock) -> None:
    """Run maintenance.housekeeping once an hour until cancelled."""
    while True:
        await asyncio.sleep(HOUSEKEEPING_INTERVAL_SECONDS)
        try:
            await asyncio.to_thread(housekeeping, settings, db, clock)
        except Exception:
            logger.exception("housekeeping failed")


async def leftovers_loop(settings: Settings, clock: Clock) -> None:
    """Run maintenance.prune_partials once a day until cancelled, first an hour after the start."""
    await asyncio.sleep(HOUSEKEEPING_INTERVAL_SECONDS)
    while True:
        try:
            await asyncio.to_thread(prune_partials, settings, clock())
        except Exception:
            logger.exception("removing leftover uploads failed")
        await asyncio.sleep(LEFTOVERS_INTERVAL_SECONDS)


def create_app(
    settings: Settings | None = None,
    clock: Clock = utcnow,
    connections: Mapping[str, tuple[Any | None, Any | None]] | None = None,
    factories: Mapping[str, Factory] | None = None,
) -> FastAPI:
    """Build the FastAPI app; settings come from the environment unless given.

    For tests, `connections` gives a service's client and account, and `factories` replaces how they are built.
    """
    if settings is None:
        start_logging()
        settings = load_settings()
    if settings.umask is not None:
        os.umask(settings.umask)  # before anything is written: applies to every new file and folder
    db = Database(settings.data_dir / "atelier.db")
    handover = create_handover(settings, db, clock)
    db.migrate()
    factories = {key: connector.build for key, connector in CONNECTORS.items()} | dict(factories or {})
    given = dict(connections or {})
    injected = [obj for pair in given.values() for obj in pair]  # the caller closes these
    connected = {key: given[key] if key in given else connect_stored(key, factories[key], connector.load(db))
                 for key, connector in CONNECTORS.items()}
    clients = {key: client for key, (client, _) in connected.items()}
    overview = OverviewCache(clock=clock)
    jobs = JobService(settings, db, handover, clients, clock, on_result=overview.forget)
    users = UserStore(db, clock)
    setup_code = None
    if not users.has_users():
        setup_code = new_setup_code()  # new at every start, valid until the first user exists
        logger.warning("No user yet. Open /setup and enter the code %s", setup_code)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            await asyncio.to_thread(handover.purge_expired)
        except Exception:
            logger.exception("purging expired hand-over files failed")
        try:
            await asyncio.to_thread(housekeeping, settings, db, clock)
        except Exception:
            logger.exception("housekeeping failed")
        purger = asyncio.create_task(purge_loop(handover))
        keeper = asyncio.create_task(housekeeping_loop(settings, db, clock))
        sweeper = asyncio.create_task(leftovers_loop(settings, clock))
        app.state.job_pool = ThreadPoolExecutor(JOB_THREADS, thread_name_prefix="job")
        # One pool per service: a service that does not answer holds back only its own prices.
        app.state.price_pools = {key: ThreadPoolExecutor(PRICE_THREADS, thread_name_prefix=f"price-{key}")
                                 for key in SERVICES}
        for key, client in jobs.clients.items():
            if client is not None:
                run_in_worker(app, resume_jobs, app, key)
        try:
            yield
        finally:
            for task in (purger, keeper, sweeper):
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            jobs.stop()  # running jobs stop polling and are resumed at the next start
            for replaced in app.state.retired_clients:  # a job may still be sending with it
                stop_waiting(replaced)
            app.state.service_check.stop()
            for pool in (app.state.job_pool, *app.state.price_pools.values()):
                pool.shutdown(wait=False, cancel_futures=True)
            if workers := [asyncio.wrap_future(future) for future in list(app.state.workers)]:
                await asyncio.wait(workers, timeout=WORKER_WAIT_SECONDS)
            current = [*jobs.clients.values(), *app.state.accounts.values()]
            for obj in (*app.state.retired_clients, *(o for o in current if o is not None and o not in injected)):
                close_quietly(obj)

    app = FastAPI(
        title="Visu.AI Atelier",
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
    app.state.overview = overview
    app.state.users = users
    app.state.presets = Presets(settings, db, clock)
    app.state.snippets = Snippets(settings, db, clock)
    app.state.drafts = Drafts(db)
    app.state.login_throttle = LoginThrottle(clock)
    app.state.pending_logins = PendingLogins(clock)
    # wrong second-factor codes per user: only someone with the password gets that far
    app.state.code_throttle = LoginThrottle(clock)
    app.state.setup_code = setup_code
    app.state.accounts = {key: account for key, (_, account) in connected.items()}
    app.state.service_check = ServiceCheck(db, clock, app.state.accounts, lambda: usable_services(app))
    app.state.factories = factories
    # An RLock: connections.py apply_config takes it again inside web/settings_page.py _save_and_apply.
    app.state.service_lock = threading.RLock()
    app.state.retired_clients = []  # replaced clients, closed at shutdown: a worker may be using one
    app.state.balance_cache = {}  # service → (time read, credits)
    app.state.balance_locks = {key: threading.Lock() for key in SERVICES}
    app.state.workers = set()  # futures of the job pool, awaited briefly on shutdown
    app.state.translator = Translator()
    app.state.thumb_limiter = anyio.CapacityLimiter(settings.thumbnail_workers)  # memory on small machines

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:  # answers also while every worker thread waits for the share
        return {"status": "ok", "version": __version__}

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        """Browsers ask for /favicon.ico on their own, without a link and before any sign-in."""
        return FileResponse(STATIC_DIR / "favicon.ico", media_type="image/x-icon")

    app.middleware("http")(auth_middleware)  # first, so innermost: the same-origin check runs before it
    app.middleware("http")(webtemp_routes.access_log_middleware)
    app.middleware("http")(same_origin_middleware)
    app.middleware("http")(page_headers_middleware)  # outermost: also on refusals of the checks above
    error_pages.install(app)
    app.add_exception_handler(pages.ProjectMoved, pages.same_page_today)
    app.add_exception_handler(ProjectRenamed, pages.repeat_change)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.include_router(webtemp_routes.router)
    app.include_router(auth.router)
    app.include_router(pages.router)
    app.include_router(settings_page.router)
    app.include_router(two_factor.router)
    app.include_router(gallery_actions.router)
    app.include_router(frames.router)
    app.include_router(trash.router)
    app.include_router(generate.router)
    app.include_router(presets.router)
    app.include_router(drafts.router)
    app.include_router(inbox.router)
    return app
