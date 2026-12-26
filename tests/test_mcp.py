import json
import re

import httpx
import pytest
from pydantic import SecretStr

from visuai_atelier.reapi.mcp import McpError, ReapiMcp

URL = "https://api.reapi.test/api/mcp"
KEY = "sk-test-456"
INPUT = {"prompt": "a lighthouse", "size": "1920x1088", "quality": "max", "n": 1}


def tool_result(payload: dict, structured: bool = False) -> dict:
    if structured:
        return {"structuredContent": payload, "content": [{"type": "text", "text": json.dumps(payload)}]}
    return {"content": [{"type": "text", "text": json.dumps(payload)}]}


class Server:
    """Fake MCP endpoint: answers each JSON-RPC request through a handler function."""

    def __init__(self, handler, sse: bool = False, require_initialize: bool = False):
        self.handler = handler
        self.sse = sse
        self.require_initialize = require_initialize
        self.initialized = False
        self.bodies: list = []
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = json.loads(request.content)
        self.bodies.append(body)
        if body.get("method") == "initialize":
            self.initialized = True
            return self.reply(body["id"], {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                                           "serverInfo": {"name": "fake", "version": "1"}})
        if body.get("method") == "notifications/initialized":
            return httpx.Response(202)
        if self.require_initialize and not self.initialized:
            return httpx.Response(400, json={"jsonrpc": "2.0", "id": None,
                                             "error": {"code": -32000, "message": "Bad Request: Server not initialized"}})
        return self.reply(body["id"], self.handler(body["params"]["name"], body["params"]["arguments"]))

    def reply(self, request_id, result) -> httpx.Response:
        message = {"jsonrpc": "2.0", "id": request_id}
        message.update({"error": result["error"]} if "error" in result else {"result": result})
        if self.sse:
            text = f"event: message\ndata: {json.dumps(message)}\n\n"
            return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json=message)


def estimate_handler(credits=10):
    def handler(name, arguments):
        assert name == "estimate_cost"
        return tool_result({"credits": credits, "model": arguments["model"], "usd": (credits or 0) / 1000})
    return handler


def make(server: Server) -> ReapiMcp:
    return ReapiMcp(URL, SecretStr(KEY), transport=httpx.MockTransport(server))


def test_estimate_json_response():
    server = Server(estimate_handler(10))
    assert make(server).estimate_cost("gpt-image-2.6-sunburst", INPUT) == 10
    body = server.bodies[0]
    assert body["jsonrpc"] == "2.0"
    assert body["method"] == "tools/call"
    assert body["params"] == {"name": "estimate_cost", "arguments": {"model": "gpt-image-2.6-sunburst", "input": INPUT}}


def test_request_headers():
    server = Server(estimate_handler())
    make(server).estimate_cost("gpt-image-2.6-sunburst", INPUT)
    headers = server.requests[0].headers
    assert headers["authorization"] == f"Bearer {KEY}"
    assert "application/json" in headers["accept"] and "text/event-stream" in headers["accept"]
    assert headers["content-type"] == "application/json"


def test_estimate_sse_response():
    server = Server(estimate_handler(35), sse=True)
    assert make(server).estimate_cost("gpt-image-2.6-sunburst-adobe", INPUT) == 35


def test_sse_skips_other_messages():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        other = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progress": 1}}
        mine = {"jsonrpc": "2.0", "id": body["id"], "result": tool_result({"balance": 42})}
        text = f": ping\n\ndata: {json.dumps(other)}\n\nevent: message\ndata: {json.dumps(mine)}\n\n"
        return httpx.Response(200, text=text, headers={"content-type": "text/event-stream; charset=utf-8"})

    mcp = ReapiMcp(URL, SecretStr(KEY), transport=httpx.MockTransport(handler))
    assert mcp.get_balance() == 42


def test_estimate_null_credits():
    def handler(name, arguments):
        return tool_result({"credits": None, "model": arguments["model"], "note": "No price for this input"})

    assert make(Server(handler)).estimate_cost("gpt-image-2.6-sunburst", {"size": "1920x1088"}) is None


def test_balance():
    server = Server(lambda name, arguments: tool_result({"balance": 19921}, structured=True))
    assert make(server).get_balance() == 19921
    assert server.bodies[0]["params"] == {"name": "get_balance", "arguments": {}}


@pytest.mark.parametrize("payload", [{}, {"balance": None}, {"balance": "lots"}])
def test_unreadable_balance_raises(payload):
    server = Server(lambda name, arguments: tool_result(payload, structured=True))
    with pytest.raises(McpError, match="unreadable"):
        make(server).get_balance()


def test_models_and_schema_are_read():
    schema = {"type": "object", "properties": {"prompt": {"type": "string"}}, "required": ["prompt"]}
    answers = {
        "list_models": {"models": [{"id": "z-image", "endpoint": "images"}, {"id": "suno", "endpoint": "audio"}]},
        "get_model_schema": {"model": "z-image", "endpoint": "images", "input_schema": schema, "note": ""},
    }
    server = Server(lambda name, arguments: tool_result(answers[name], structured=True))
    mcp = make(server)
    assert mcp.list_models() == answers["list_models"]["models"]
    assert mcp.get_model_schema("z-image") == schema
    assert [body["params"] for body in server.bodies] == [
        {"name": "list_models", "arguments": {}}, {"name": "get_model_schema", "arguments": {"model": "z-image"}}]


@pytest.mark.parametrize("payload", [{}, {"models": None}, {"models": ["z-image"]}, {"models": [{"id": "z-image"}]},
                                     {"models": [{"id": None, "endpoint": "images"}]}])
def test_unreadable_model_list_raises(payload):
    with pytest.raises(McpError, match="list_models: unreadable result"):
        make(Server(lambda name, arguments: tool_result(payload, structured=True))).list_models()


@pytest.mark.parametrize("payload", [{}, {"input_schema": None}, {"input_schema": {"type": "object"}},
                                     {"input_schema": {"properties": ["prompt"]}}])
def test_unreadable_schema_raises(payload):
    with pytest.raises(McpError, match="get_model_schema z-image: unreadable result"):
        make(Server(lambda name, arguments: tool_result(payload, structured=True))).get_model_schema("z-image")


def test_jsonrpc_error_raises():
    server = Server(lambda name, arguments: {"error": {"code": -32602, "message": "Invalid params"}})
    with pytest.raises(McpError, match="Invalid params"):
        make(server).get_balance()


@pytest.mark.parametrize("sse", [False, True])
@pytest.mark.parametrize("error", ["unauthorized", ["unauthorized"], 401, True])
def test_an_error_that_is_no_object_raises(error, sse):
    with pytest.raises(McpError, match=f"MCP error: {re.escape(str(error))}"):
        make(Server(lambda name, arguments: {"error": error}, sse=sse)).get_balance()


@pytest.mark.parametrize("result", ["ok", ["ok"], {"content": "ok"}, {"content": ["ok"]}, {"content": 1},
                                    {"content": [{"type": "text", "text": 1}]}])
def test_an_unreadable_result_raises(result):
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": json.loads(request.content)["id"], "result": result})

    with pytest.raises(McpError, match="get_balance: un"):
        ReapiMcp(URL, SecretStr(KEY), transport=httpx.MockTransport(answer)).get_balance()


def test_a_stream_with_other_values_is_read():
    def answer(request: httpx.Request) -> httpx.Response:
        mine = {"jsonrpc": "2.0", "id": json.loads(request.content)["id"], "result": tool_result({"balance": 42})}
        return httpx.Response(200, text=f'data: "hello"\n\ndata: [1]\n\ndata: {json.dumps(mine)}\n\n',
                              headers={"content-type": "text/event-stream"})

    assert ReapiMcp(URL, SecretStr(KEY), transport=httpx.MockTransport(answer)).get_balance() == 42


def test_tool_error_raises():
    server = Server(lambda name, arguments: {"isError": True, "content": [{"type": "text", "text": "unknown model"}]})
    with pytest.raises(McpError, match="unknown model"):
        make(server).estimate_cost("nope", INPUT)


def test_http_error_raises():
    mcp = ReapiMcp(URL, SecretStr(KEY), transport=httpx.MockTransport(lambda request: httpx.Response(401, text="bad key")))
    with pytest.raises(McpError):
        mcp.get_balance()


def test_network_error_raises():
    def handler(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(McpError):
        ReapiMcp(URL, SecretStr(KEY), transport=httpx.MockTransport(handler)).get_balance()


def test_initialize_then_retry():
    server = Server(lambda name, arguments: tool_result({"balance": 7}), require_initialize=True)
    assert make(server).get_balance() == 7
    methods = [body["method"] for body in server.bodies]
    assert methods == ["tools/call", "initialize", "notifications/initialized", "tools/call"]


def test_initialize_only_once():
    server = Server(lambda name, arguments: tool_result({"balance": 7}), require_initialize=True)
    mcp = make(server)
    mcp.get_balance()
    mcp.get_balance()
    assert [body["method"] for body in server.bodies].count("initialize") == 1


def test_single_message_per_request():
    server = Server(estimate_handler())
    mcp = make(server)
    mcp.estimate_cost("gpt-image-2.6-sunburst", INPUT)
    mcp.get_balance  # noqa: B018 - attribute exists
    assert all(isinstance(body, dict) for body in server.bodies)
    ids = [body["id"] for body in server.bodies if "id" in body]
    assert len(ids) == len(set(ids))


def test_api_key_not_in_repr():
    assert KEY not in repr(make(Server(estimate_handler())))
