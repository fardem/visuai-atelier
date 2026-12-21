"""Balance and price estimate for kie.ai. It has no price endpoint: estimates come from kie/prices.py."""

from typing import Any

import httpx
from pydantic import SecretStr

from ..services import AccountError
from .client import envelope_error, open_http, read_envelope
from .prices import credits_for


class KieAccount:
    def __init__(self, base_url: str, api_key: SecretStr, transport: httpx.BaseTransport | None = None,
                 timeout: float = 20.0) -> None:
        self._http = open_http(base_url, api_key, transport, timeout)

    def __repr__(self) -> str:
        return f"KieAccount({self._http.base_url})"

    def close(self) -> None:
        self._http.close()

    def estimate_cost(self, model: str, input: dict[str, Any]) -> float | None:
        """Credits the task would cost, or None without a known price."""
        return credits_for(model, input["input"])

    def get_balance(self) -> float:
        try:
            response = self._http.get("/api/v1/chat/credit")
        except httpx.HTTPError as exc:
            raise AccountError(f"kie.ai not reachable: {exc}") from exc
        body = read_envelope(response)
        if body is None or body["code"] != 200:
            raise AccountError(str(envelope_error(response, body)))
        if not isinstance(body.get("data"), int | float):
            raise AccountError("kie.ai sent no balance")
        return float(body["data"])
