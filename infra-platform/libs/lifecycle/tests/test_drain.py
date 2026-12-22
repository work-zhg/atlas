"""停机摘流：真的起一个 uvicorn 进程、发 SIGTERM，看外面看到什么。"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import textwrap
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from atlas_lifecycle import Drain
from fastapi import FastAPI

_APP = """
import asyncio, sys
from contextlib import asynccontextmanager
from atlas_lifecycle import Drain, serve
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

drain = Drain(delay_s=float(sys.argv[2]))

@asynccontextmanager
async def lifespan(app):
    async with drain.running(lambda: print("DRAIN", flush=True)):
        yield
    print("CLOSED", flush=True)

app = FastAPI(lifespan=lifespan)
drain.mount(app, detail=lambda: {"root": "k1"})

@app.get("/work")
async def work(seconds: float = 0):
    await asyncio.sleep(seconds)
    return {"done": True}

@app.get("/events")
async def events():
    async def frames():
        while not drain.draining:
            yield b": ping\\n\\n"
            await asyncio.sleep(0.05)
    return StreamingResponse(frames(), media_type="text/event-stream")

serve(app, host="127.0.0.1", port=int(sys.argv[1]), graceful_s=3, log_level="warning")
"""


class Replica:
    def __init__(self, path: Path, delay_s: float) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.process = subprocess.Popen(
            [sys.executable, str(path), str(self.port), str(delay_s)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.until(lambda: self.get("/readyz") == 200, 15)

    def get(self, path: str) -> int | None:
        """状态码；连不上（端口已经关了）为空。"""
        try:
            return httpx.get(self.url + path, timeout=5, trust_env=False).status_code
        except httpx.TransportError:
            return None

    def until(self, ok: Callable[[], bool], timeout_s: float) -> float:
        start = time.monotonic()
        while not ok():
            assert time.monotonic() - start < timeout_s, "等不到期望的状态"
            time.sleep(0.02)
        return time.monotonic() - start

    def term(self) -> None:
        self.process.send_signal(signal.SIGTERM)

    def output(self) -> str:
        return self.process.communicate(timeout=15)[0]


@pytest.fixture
def start(tmp_path: Path) -> Iterator[Callable[[float], Replica]]:
    path = tmp_path / "app.py"
    path.write_text(textwrap.dedent(_APP))
    started: list[Replica] = []

    def go(delay_s: float) -> Replica:
        started.append(Replica(path, delay_s))
        return started[-1]

    yield go
    for r in started:
        if r.process.poll() is None:
            r.process.kill()
            r.process.wait()


def test_keeps_serving_after_it_stops_being_ready(start: Callable[[float], Replica]) -> None:
    """摘流要一会儿才传到各处：这几秒里新来的请求照常处理，之后才关端口。"""
    r = start(1.0)
    sent = time.monotonic()
    r.term()
    r.until(lambda: r.get("/readyz") == 503, 1)
    assert r.get("/healthz") == 200, "正在停不等于坏了：存活探针不能失败"
    assert r.get("/work") == 200
    r.until(lambda: r.get("/work") is None, 5)
    assert time.monotonic() - sent >= 1.0
    out = r.output()
    assert out.count("DRAIN") == 1
    assert "CLOSED" in out, "lifespan 的收尾要跑完"


def test_streams_end_and_running_requests_finish(start: Callable[[float], Replica]) -> None:
    r = start(0.3)
    with (
        httpx.Client(base_url=r.url, timeout=10, trust_env=False) as c,
        c.stream("GET", "/events") as events,
    ):
        frames = events.iter_bytes()
        next(frames)
        work = subprocess.Popen(
            [
                sys.executable,
                "-c",
                f"import httpx; print(httpx.get('{r.url}/work?seconds=1',"
                "timeout=10, trust_env=False).json())",
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        time.sleep(0.6)  # 等它发出去
        r.term()
        for _ in frames:  # 事件流自己结束，不用等到强制断开
            pass
    assert "True" in work.communicate(timeout=10)[0]
    assert "CLOSED" in r.output()


def test_a_request_that_never_ends_does_not_block_shutdown(
    start: Callable[[float], Replica],
) -> None:
    r = start(0.0)
    hung = subprocess.Popen(
        [
            sys.executable,
            "-c",
            f"import httpx; httpx.get('{r.url}/work?seconds=60', timeout=60, trust_env=False)",
        ],
        stderr=subprocess.DEVNULL,
    )
    time.sleep(0.6)
    began = time.monotonic()
    r.term()
    assert "CLOSED" in r.output(), "等够 graceful_s 就取消，收尾照样要跑"
    assert time.monotonic() - began < 8
    hung.wait(timeout=10)


def test_a_second_sigterm_stops_right_away(start: Callable[[float], Replica]) -> None:
    r = start(30.0)
    r.term()
    r.until(lambda: r.get("/readyz") == 503, 1)
    r.term()
    assert "CLOSED" in r.output()


def test_only_waits_behind_a_load_balancer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KUBERNETES_SERVICE_HOST", raising=False)
    assert Drain()._delay_s == 0
    monkeypatch.setitem(os.environ, "KUBERNETES_SERVICE_HOST", "10.0.0.1")
    assert Drain()._delay_s == 5


async def test_a_failing_callback_does_not_skip_the_rest() -> None:
    drain, seen = Drain(delay_s=0), []

    def broken() -> None:
        raise RuntimeError("x")

    async with drain.running(broken, lambda: seen.append(1)):
        assert not drain.draining
    drain.begin()
    assert drain.draining and seen == [1]


async def test_the_same_app_can_be_started_again() -> None:
    """测试里同一个应用会起停几次：再起来时又是就绪的，上一次的回调不再调。"""
    drain, first, second = Drain(delay_s=0), [], []
    async with drain.running(lambda: first.append(1)):
        pass
    async with drain.running(lambda: second.append(1)):
        assert not drain.draining
    assert first == [1] and second == [1]


async def test_probes() -> None:
    app, drain = FastAPI(), Drain(delay_s=0)
    drain.mount(app, detail=lambda: {"root": "k1"})
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as client:
        assert (await client.get("/readyz")).json() == {"status": "ok", "root": "k1"}
        drain.begin()
        assert (await client.get("/readyz")).status_code == 503
        assert (await client.get("/healthz")).status_code == 200
