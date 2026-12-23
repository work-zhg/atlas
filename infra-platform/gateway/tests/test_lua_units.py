"""Lua 模块单独的用例：网段匹配（tests/lua 里的 Lua 脚本）、拉公钥用的最小 HTTP 客户端。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fake_ngx import Clock, LuaWorker, RedisHosts, Upstream

LUA_SRC = Path(__file__).resolve().parents[1] / "src" / "atlas_gateway" / "lua"
SCRIPTS = sorted((Path(__file__).resolve().parent / "lua").glob("*_test.lua"))


def _worker(upstream: Upstream = lambda _: b"") -> LuaWorker:
    return LuaWorker(
        package_path=f"{LUA_SRC}/?.lua",
        shared={},
        clock=Clock(),
        upstream=upstream,
        redis_hosts=RedisHosts(),
    )


@pytest.mark.parametrize("script", SCRIPTS, ids=[p.stem for p in SCRIPTS])
def test_lua(script: Path) -> None:
    _worker().run(script.read_text(encoding="utf-8"))  # 不对就在 Lua 里 error


def _get(answer: bytes) -> object:
    sent: list[bytes] = []

    def upstream(request: bytes) -> bytes:
        sent.append(request)
        return answer

    got = _worker(upstream).require("atlas_gw.http")[b"get"](b"10.0.0.1", 80, b"uc.test", b"/k", 9)
    assert sent[-1].startswith(b"GET /k HTTP/1.0\r\nHost: uc.test\r\n")
    return got


@pytest.mark.parametrize(
    "answer",
    [
        b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello+more",
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nhe\r\n3\r\nllo\r\n0\r\n\r\n",
        b"HTTP/1.0 200 OK\r\n\r\nhello",  # 没说多长：读到关连接
    ],
    ids=["length", "chunked", "until-close"],
)
def test_http_get_reads_the_body(answer: bytes) -> None:
    got = _get(answer)
    assert (got[b"status"], got[b"body"]) == (200, b"hello")


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        (b"", "读状态行失败"),
        (b"SSH-2.0-x\r\n", "状态行不对"),
        (b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nhi", "读响应体失败"),
        (b"HTTP/1.1 200 OK\r\nContent-Length: 999999\r\n\r\n", "响应太大"),
    ],
)
def test_http_get_reports_bad_answers(answer: bytes, why: str) -> None:
    got, reason = _get(answer)
    assert got is None and why in reason.decode()


def test_http_get_reports_a_refused_connection() -> None:
    def refused(_request: bytes) -> bytes:
        raise ConnectionRefusedError("connection refused")

    http = _worker(refused).require("atlas_gw.http")
    got, reason = http[b"get"](b"10.0.0.1", 80, b"uc.test", b"/k", 9)
    assert got is None and "连不上 10.0.0.1:80" in reason.decode()
