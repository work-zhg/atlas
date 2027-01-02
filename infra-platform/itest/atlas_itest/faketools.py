from __future__ import annotations

import json
import os
import re
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

TOKEN = os.environ.get("FAKE_TOOLS_TOKEN", "")
SEEN: deque[dict[str, Any]] = deque(maxlen=500)
BOXES: dict[str, dict[str, Any]] = {}
TOOLS = [
    {
        "name": "query",
        "description": "按名称查询客户，返回客户编号",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "客户名称"}},
            "required": ["name"],
        },
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "order",
        "description": "给客户下单",
        "inputSchema": {
            "type": "object",
            "properties": {
                "customer": {"type": "string", "description": "客户编号"},
                "count": {"type": "integer", "description": "数量"},
            },
            "required": ["customer", "count"],
        },
        "annotations": {"readOnlyHint": False},
    },
    {
        "name": "broken",
        "description": "总是失败的工具，用来测试报错",
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True},
    },
]


def openapi(base: str) -> dict[str, Any]:
    text = {"application/json": {"schema": {"type": "object"}}}
    done = {"200": {"description": "成功", "content": text}}
    order = {
        "type": "object",
        "properties": {"item": {"type": "string"}, "count": {"type": "integer"}},
        "required": ["item"],
    }
    where = {"name": "order_id", "in": "path", "required": True, "schema": {"type": "string"}}
    detail = {"name": "detail", "in": "query", "schema": {"type": "string"}}
    return {
        "openapi": "3.0.3",
        "info": {"title": "订单服务", "version": "1.0"},
        "servers": [{"url": base}],
        "components": {"securitySchemes": {"token": {"type": "http", "scheme": "bearer"}}},
        "security": [{"token": []}],
        "paths": {
            "/orders/{order_id}": {
                "get": {
                    "operationId": "getOrder",
                    "summary": "查一个订单",
                    "parameters": [where, detail],
                    "responses": done,
                }
            },
            "/orders": {
                "post": {
                    "operationId": "createOrder",
                    "summary": "新建订单",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": order}},
                    },
                    "responses": done,
                }
            },
        },
    }


def called(name: str, given: dict[str, Any]) -> dict[str, Any]:
    if name == "query":
        text, wrong = f"客户「{given.get('name')}」的编号是 C-1024", False
    elif name == "order":
        text, wrong = f"已给 {given.get('customer')} 下单 {given.get('count')} 件", False
    elif name == "broken":
        text, wrong = "库存系统正在盘点，暂时查不了", True
    else:
        text, wrong = f"{name} 已处理", False
    return {"content": [{"type": "text", "text": text}], "isError": wrong}


def answered(
    method: str, params: dict[str, Any], tools: list[dict[str, Any]]
) -> dict[str, Any] | None:
    if method == "initialize":
        return {
            "protocolVersion": params.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "fake-tools", "version": "1.0"},
        }
    if method == "tools/list":
        return {"tools": tools}
    if method == "tools/call":
        return called(params["name"], params.get("arguments") or {})
    return {} if method == "ping" else None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _reply(self, status: int, body: Any = None) -> None:
        raw = b"" if body is None else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _given(self) -> Any:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        return json.loads(raw) if raw else None

    def _handle(self) -> None:
        url, body = urlsplit(self.path), self._given()
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/healthz":
            return self._reply(200, {"ok": True})
        if url.path == "/openapi.json":
            return self._reply(200, openapi(f"http://{self.headers.get('Host')}"))
        inside = re.fullmatch(r"/box/([\w-]+)/mcp", url.path)
        box = BOXES.get(inside.group(1), {}) if inside else {}
        if box.get("down"):
            self.close_connection = True
            return None
        if self.headers.get("Authorization") != f"Bearer {box.get('token', TOKEN)}":
            return self._reply(401, {"error": "要带凭据"})
        if change := re.fullmatch(r"/set/([\w-]+)", url.path):
            BOXES[change.group(1)] = body or {}
            return self._reply(200, {"ok": True})
        if url.path == "/log":
            wanted = query.get("mark", "")
            return self._reply(
                200, [s for s in SEEN if wanted in json.dumps(s, ensure_ascii=False)]
            )
        SEEN.append({"method": self.command, "path": url.path, "query": query, "body": body})
        if found := re.fullmatch(r"/mcp(?:-(\d+)ms)?", url.path):
            if isinstance(body, dict) and body.get("method") == "tools/call":
                time.sleep(int(found.group(1) or 0) / 1000)
            return self._rpc(body)
        if inside:
            return self._rpc(body, box.get("tools"))
        if found := re.fullmatch(r"/orders/([^/]+)", url.path):
            caller = self.headers.get("X-Auth-Uid", "")
            order = {"id": found.group(1), "status": "已发货", "caller": caller, **query}
            return self._reply(200, order)
        if url.path == "/orders":
            return self._reply(200, {"id": "O-2048", **(body or {})})
        return self._reply(404, {"error": "没有这个地址"})

    def _rpc(self, body: Any, tools: list[dict[str, Any]] | None = None) -> None:
        if not isinstance(body, dict):
            return self._reply(405 if self.command != "POST" else 400, {"error": "只收 JSON-RPC"})
        if "id" not in body:
            return self._reply(202)
        result = answered(body["method"], body.get("params") or {}, tools or TOOLS)
        reply: dict[str, Any] = {"jsonrpc": "2.0", "id": body["id"]}
        if result is None:
            return self._reply(200, reply | {"error": {"code": -32601, "message": "没有这个方法"}})
        return self._reply(200, reply | {"result": result})

    do_GET = do_POST = do_DELETE = _handle

    def log_message(self, format: str, *args: Any) -> None:
        return


if __name__ == "__main__":
    ThreadingHTTPServer.request_queue_size = 256
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
