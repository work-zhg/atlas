from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs

import httpx

__all__ = ["Asked", "FakePrometheus"]

type Line = tuple[dict[str, str], Callable[[float], float | str | None]]


@dataclass(frozen=True)
class Asked:
    promql: str
    start: float
    end: float | None = None
    step: float | None = None


@dataclass
class FakePrometheus:
    lines: list[Line] = field(default_factory=list)
    asked: list[Asked] = field(default_factory=list)
    hosts: list[str] = field(default_factory=list)
    login: tuple[str, str] | None = None
    error: tuple[int, str, str] | None = None
    down: bool = False
    scalar: bool = False
    metadata: dict[str, list[dict[str, str]]] = field(
        default_factory=lambda: {
            "node_load1": [{"type": "gauge", "help": "1m load average", "unit": ""}],
            "node_memory_MemTotal_bytes": [{"type": "gauge", "help": "Memory", "unit": ""}],
        }
    )

    def transport(self, ip: str) -> httpx.AsyncBaseTransport:
        return httpx.MockTransport(self._handle)

    def _wanted(self, promql: str) -> list[Line]:
        return [
            (m, value)
            for m, value in self.lines
            if "__metric__" not in m or f'"__metric__", "{m["__metric__"]}"' in promql
        ]

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.hosts.append(request.headers["host"])
        if self.down:
            raise httpx.ConnectError("connection refused")
        if self.login is not None:
            want = "Basic " + base64.b64encode(":".join(self.login).encode()).decode()
            if request.headers.get("authorization") != want:
                return httpx.Response(401, text="Unauthorized")
        if request.url.path == "/api/v1/status/buildinfo":
            return _ok({"version": "3.13.7"})
        if request.url.path == "/api/v1/metadata":
            return _ok(self.metadata)
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        promql = form["query"]
        if promql == "vector(1)":
            return _ok({"resultType": "vector", "result": [{"metric": {}, "value": [0, "1"]}]})
        if self.error is not None:
            status, kind, text = self.error
            return httpx.Response(
                status, json={"status": "error", "errorType": kind, "error": text}
            )
        if request.url.path == "/api/v1/query":
            at = float(form["time"])
            self.asked.append(Asked(promql, at))
            if self.scalar:
                return _ok({"resultType": "scalar", "result": [at, "1"]})
            found = [(m, value(at)) for m, value in self._wanted(promql)]
            result = [{"metric": m, "value": [at, str(v)]} for m, v in found if v is not None]
            return _ok({"resultType": "vector", "result": result})
        start, end, step = (float(form[k]) for k in ("start", "end", "step"))
        self.asked.append(Asked(promql, start, end, step))
        times = [start + i * step for i in range(int((end - start) // step) + 1)]
        matrix = [
            {"metric": m, "values": [[t, str(v)] for t in times if (v := value(t)) is not None]}
            for m, value in self._wanted(promql)
        ]
        return _ok({"resultType": "matrix", "result": [s for s in matrix if s["values"]]})


def _ok(data: Any) -> httpx.Response:
    return httpx.Response(200, json={"status": "success", "data": data})
