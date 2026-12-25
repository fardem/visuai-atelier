"""Balance and price estimate for BeatAPI. It prices no single task: estimates come from beatapi/prices.py."""

from collections.abc import Callable, Mapping
from typing import Any

import httpx
from pydantic import SecretStr

from ..kie.price_check import Difference
from ..services import AccountError
from .client import answer_error, answer_part, open_http
from .price_check import differences, fetch_rows
from .prices import credits_for


def _fetch_schemas(http: httpx.Client) -> dict[str, dict[str, Any]]:
    """httpx.HTTPError or ValueError if the list cannot be read."""
    response = http.get("/v1/media/models")
    response.raise_for_status()
    listed = answer_part(response, "data").get("data")
    try:
        schemas = {model["id"]: model["input_schema"] for model in listed if model["media_type"] in ("image", "video")}
        readable = schemas and all(isinstance(schema["properties"], dict) for schema in schemas.values())
    except (KeyError, TypeError):
        readable = False
    if not readable:
        raise ValueError("unexpected structure")
    return schemas


class BeatAccount:
    def __init__(self, base_url: str, api_key: SecretStr, transport: httpx.BaseTransport | None = None,
                 timeout: float = 20.0, prices: Callable[[], Mapping[str, float]] = dict) -> None:
        """`prices` gives the prices that were taken over from the list, by key in prices.LISTED."""
        self._http = open_http(base_url, api_key, transport, timeout)
        self._prices = prices
        self._transport, self._timeout = transport, timeout

    def __repr__(self) -> str:
        return f"BeatAccount({self._http.base_url})"

    def close(self) -> None:
        self._http.close()

    def estimate_cost(self, model: str, input: dict[str, Any]) -> float | None:
        """Credits (dollars) the task would cost, or None without a known price."""
        return credits_for(model, input, self._prices())

    def get_balance(self) -> float:
        try:
            response = self._http.get("/v1/usage", params={"period": "24h"})  # the balance does not depend on it
        except httpx.HTTPError as exc:
            raise AccountError(f"BeatAPI not reachable: {exc}") from exc
        if response.status_code != 200:
            raise AccountError(str(answer_error(response)))
        balance = answer_part(response, "data").get("credit_balance")
        if not isinstance(balance, int | float):
            raise AccountError("BeatAPI sent no balance")
        return float(balance)

    def price_differences(self) -> list[Difference]:
        """Where BeatAPI's price list differs from beatapi/prices.py. The list is public: it is read without the key."""
        return differences(self._public("price list", fetch_rows), self._prices())

    def model_schemas(self) -> dict[str, dict[str, Any]]:
        """Model id → JSON schema of its payload, for images and videos. The list is public, too."""
        return self._public("model list", _fetch_schemas)

    def _public(self, name: str, fetch: Callable[[httpx.Client], Any]) -> Any:
        try:
            with httpx.Client(base_url=self._http.base_url, transport=self._transport, timeout=self._timeout) as http:
                return fetch(http)
        except (httpx.HTTPError, ValueError) as exc:
            reason = str(exc).partition("\n")[0]  # httpx adds a line with a link to the HTTP status
            raise AccountError(f"{name} not readable: {reason}") from exc
