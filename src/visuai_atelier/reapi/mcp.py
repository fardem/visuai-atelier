"""Minimal client for reAPI's MCP endpoint: price estimate, balance, models and their schemas.

The OpenAPI spec has no REST endpoint for these, so the app calls four MCP
tools. The server is stateless Streamable HTTP: one JSON-RPC message per
request, answered as JSON or as an SSE stream. Jobs never go through MCP.

Live check with the stored key (free, creates no task):
    python -m visuai_atelier.reapi.mcp
"""

import itertools
import json
from typing import Any

import httpx
from pydantic import SecretStr

from .. import __version__
from ..config import load_settings
from ..services import AccountError

PROTOCOL_VERSION = "2025-06-18"


class McpError(AccountError):
    pass


class McpToolError(McpError):
    """The server answered, but not with what was asked for."""


def _messages_from_sse(text: str) -> list[dict[str, Any]]:
    """JSON-RPC messages from an SSE body; each event's data lines joined with newlines."""
    messages: list[dict[str, Any]] = []
    data: list[str] = []
    for line in [*text.splitlines(), ""]:
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        elif not line and data:
            try:
                messages.append(json.loads("\n".join(data)))
            except ValueError:
                pass
            data = []
    return messages


def _needs_initialize(message: str) -> bool:
    return "initializ" in message.lower()


class ReapiMcp:
    def __init__(
        self,
        url: str,
        api_key: SecretStr,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 20.0,
    ) -> None:
        httpx.URL(url)  # raises for an address that no request can go to, as httpx.Client does with base_url
        self.url = url
        self._http = httpx.Client(
            headers={
                "Authorization": f"Bearer {api_key.get_secret_value()}",
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            transport=transport,
            timeout=timeout,
        )
        self._ids = itertools.count(1)
        self._session_id: str | None = None
        self.initialized = False
        self.last_format: str | None = None  # "json" or "sse", for the live check

    def __repr__(self) -> str:
        return f"ReapiMcp({self.url})"

    def close(self) -> None:
        self._http.close()

    def estimate_cost(self, model: str, input: dict[str, Any]) -> int | None:
        """Credits the task would cost, or None if reAPI has no price for this input."""
        credits = self._call_tool("estimate_cost", {"model": model, "input": input}).get("credits")
        return int(credits) if credits is not None else None

    def get_balance(self) -> int:
        data = self._call_tool("get_balance", {})
        try:
            return int(data["balance"])
        except (KeyError, TypeError, ValueError) as exc:
            raise McpError("get_balance: unreadable result") from exc

    def list_models(self) -> list[dict[str, str]]:
        """Every model with at least its `id` and `endpoint` (images, videos, audio, text)."""
        models = self._call_tool("list_models", {}).get("models")
        if not isinstance(models, list) or not all(
                isinstance(model, dict) and isinstance(model.get("id"), str) and isinstance(model.get("endpoint"), str)
                for model in models):
            raise McpError("list_models: unreadable result")
        return models

    def get_model_schema(self, model: str) -> dict[str, Any]:
        """The JSON schema of the request body, always with `properties`."""
        schema = self._call_tool("get_model_schema", {"model": model}).get("input_schema")
        if not isinstance(schema, dict) or not isinstance(schema.get("properties"), dict):
            raise McpToolError(f"get_model_schema {model}: unreadable result")
        return schema

    def _call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        params = {"name": name, "arguments": arguments}
        try:
            result = self._request("tools/call", params)
        except McpError as exc:
            if self.initialized or not _needs_initialize(str(exc)):
                raise
            self._initialize()
            result = self._request("tools/call", params)
        if result.get("isError"):
            raise McpToolError(self._text(result) or f"{name} failed")
        data = result.get("structuredContent")
        if data is None:
            try:
                data = json.loads(self._text(result))
            except ValueError as exc:
                raise McpError(f"{name}: unreadable result") from exc
        if not isinstance(data, dict):
            raise McpError(f"{name}: unexpected result")
        return data

    @staticmethod
    def _text(result: dict[str, Any]) -> str:
        return "".join(part.get("text", "") for part in result.get("content") or [] if part.get("type") == "text")

    def _initialize(self) -> None:
        self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "visuai-atelier", "version": __version__},
            },
        )
        self.initialized = True
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _post(self, message: dict[str, Any]) -> httpx.Response:
        headers = {"Mcp-Session-Id": self._session_id} if self._session_id else {}
        try:
            response = self._http.post(self.url, json=message, headers=headers)
        except httpx.HTTPError as exc:
            raise McpError(f"MCP endpoint not reachable: {exc}") from exc
        self._session_id = response.headers.get("mcp-session-id", self._session_id)
        return response

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        request_id = next(self._ids)
        response = self._post({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        if response.headers.get("content-type", "").startswith("text/event-stream"):
            self.last_format = "sse"
            messages = _messages_from_sse(response.text)
        else:
            self.last_format = "json"
            try:
                body = response.json()
            except ValueError:
                body = None
            messages = [body] if isinstance(body, dict) else []
        message = next((m for m in messages if m.get("id") == request_id), None)
        if message is None:
            # Errors about the session itself come back without request_id.
            message = next((m for m in messages if "error" in m), None)
        if message is None:
            raise McpError(f"MCP HTTP {response.status_code}: no answer to {method}")
        if "error" in message:
            error = message["error"] or {}
            raise McpError(f"MCP error {error.get('code')}: {error.get('message')}")
        if response.status_code >= 400:
            raise McpError(f"MCP HTTP {response.status_code}")
        return message.get("result") or {}


def main() -> None:
    from ..db import Database
    from .settings import import_reapi_from_env, load_reapi_config

    settings = load_settings()
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    import_reapi_from_env(db, settings)
    config = load_reapi_config(db)
    if not config.has_key:
        raise SystemExit("no reAPI key: set it in the Atelier settings")
    mcp = ReapiMcp(config.mcp_url, config.secret())
    payload = {"prompt": "test", "size": "1920x1088", "quality": "max", "complexity": "high",
               "output_format": "png", "n": 1}
    print("balance (credits):", mcp.get_balance())
    print("estimate gpt-image-2.6-sunburst 1920x1088 (credits):", mcp.estimate_cost("gpt-image-2.6-sunburst", payload))
    print("response format:", mcp.last_format, "| initialize needed:", mcp.initialized)


if __name__ == "__main__":
    main()
