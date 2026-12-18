"""Build the reAPI client and MCP from the stored settings and swap them while the app runs."""

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI

from .client import ReapiClient
from .mcp import ReapiMcp
from .settings import ReapiConfig

ReapiFactory = Callable[[ReapiConfig], tuple[Any | None, Any | None]]


def build_reapi(config: ReapiConfig) -> tuple[ReapiClient | None, ReapiMcp | None]:
    if not config.has_key:
        return None, None
    return ReapiClient(config.base_url, config.secret()), ReapiMcp(config.mcp_url, config.secret())


def close_quietly(obj: Any) -> None:
    close = getattr(obj, "close", None)
    if callable(close):
        close()


def apply_reapi_config(app: FastAPI, config: ReapiConfig) -> bool:
    """Swap client and MCP for the ones built from `config`.

    The old objects are kept in `app.state.retired_reapi` and closed at shutdown: a worker may be using
    one right now. True when there was no client before and there is one now; the caller then resumes
    pending jobs in a worker.
    """
    client, mcp = app.state.reapi_factory(config)
    state = app.state
    with state.reapi_lock:
        old_client, old_mcp = state.jobs.client, state.mcp
        state.jobs.client = client
        state.mcp = mcp
        state.balance_cache.update(at=None, value=None)
        state.retired_reapi.extend(obj for obj in (old_client, old_mcp) if obj is not None)
    return old_client is None and client is not None
