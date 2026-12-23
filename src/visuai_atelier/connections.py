"""How each service is configured and connected, and swapping a connection while the app runs."""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import FastAPI

from .beatapi import settings as beatapi_settings
from .beatapi.account import BeatAccount
from .beatapi.client import BeatClient
from .db import Database
from .kie import settings as kie_settings
from .kie.account import KieAccount
from .kie.client import KieClient
from .reapi import settings as reapi_settings
from .reapi.client import ReapiClient
from .reapi.mcp import ReapiMcp
from .services import KeyConfig

logger = logging.getLogger("visuai_atelier")

# From a config: the client for jobs and the account for price and balance; both None without a key.
Factory = Callable[[Any], tuple[Any | None, Any | None]]


@dataclass(frozen=True)
class Connector:
    addresses: Mapping[str, str]  # address field of the config → default
    config: Callable[..., KeyConfig]  # (api_key, **addresses)
    load: Callable[[Database], KeyConfig]
    save: Callable[..., KeyConfig]  # (db, api_key, **addresses)
    build: Factory


def build_reapi(config: reapi_settings.ReapiConfig) -> tuple[ReapiClient | None, ReapiMcp | None]:
    if not config.has_key:
        return None, None
    return ReapiClient(config.base_url, config.secret()), ReapiMcp(config.mcp_url, config.secret())


def build_kie(config: kie_settings.KieConfig) -> tuple[KieClient | None, KieAccount | None]:
    if not config.has_key:
        return None, None
    return KieClient(config.base_url, config.secret()), KieAccount(config.base_url, config.secret(), prices=config.prices)


def build_beatapi(config: beatapi_settings.BeatConfig) -> tuple[BeatClient | None, BeatAccount | None]:
    if not config.has_key:
        return None, None
    return (BeatClient(config.base_url, config.secret()),
            BeatAccount(config.base_url, config.secret(), prices=config.prices))


CONNECTORS: dict[str, Connector] = {
    "reapi": Connector(
        {"base_url": reapi_settings.DEFAULT_BASE_URL, "mcp_url": reapi_settings.DEFAULT_MCP_URL},
        reapi_settings.ReapiConfig, reapi_settings.load_reapi_config, reapi_settings.save_reapi_config, build_reapi),
    "kie": Connector(
        {"base_url": kie_settings.DEFAULT_BASE_URL},
        kie_settings.KieConfig, kie_settings.load_kie_config, kie_settings.save_kie_config, build_kie),
    "beatapi": Connector(
        {"base_url": beatapi_settings.DEFAULT_BASE_URL},
        beatapi_settings.BeatConfig, beatapi_settings.load_beatapi_config, beatapi_settings.save_beatapi_config,
        build_beatapi),
}


def connect_stored(service: str, factory: Factory, config: KeyConfig) -> tuple[Any | None, Any | None]:
    """Both None if no client can be built with the stored key or address: the app has to start to correct them."""
    try:
        return factory(config)
    except (ValueError, httpx.InvalidURL) as exc:
        logger.error("%s is off: its key or address cannot be used (%s). Enter it again in Settings", service,
                     type(exc).__name__)
        return None, None


def close_quietly(obj: Any) -> None:
    close = getattr(obj, "close", None)
    if callable(close):
        close()


def apply_config(app: FastAPI, service: str, config: KeyConfig) -> bool:
    """Swap the service's client and account for the ones built from `config`.

    The old objects are kept in `app.state.retired_clients` and closed at shutdown: a worker may be using
    one. True when there was no client before and there is one after; the caller then resumes the service's
    pending jobs in a worker.
    """
    client, account = app.state.factories[service](config)
    state = app.state
    with state.service_lock:
        old_client, old_account = state.jobs.clients.get(service), state.accounts.get(service)
        state.jobs.clients[service] = client
        state.accounts[service] = account
        state.balance_cache.pop(service, None)
        state.retired_clients.extend(obj for obj in (old_client, old_account) if obj is not None)
    return old_client is None and client is not None
