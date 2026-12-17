"""Application factory."""

from fastapi import FastAPI

from .clock import Clock, utcnow
from .config import Settings, load_settings


def create_app(settings: Settings | None = None, clock: Clock = utcnow) -> FastAPI:
    """Build the FastAPI app. Without arguments, settings come from the environment."""
    settings = settings or load_settings()

    app = FastAPI(title="Visu.AI.l Atelier", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.clock = clock

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app
