"""两台网关合起来数登录失败：共用一个 Redis；Redis 停了各数各的，登录照常。"""

from __future__ import annotations

import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from gw_harness import Gateway

REDIS_IMAGE = "redis:7-alpine"
PASSWORD = "p@ss"
LOGIN = "/uc/api/v1/auth/login"


def _docker(*args: str) -> str:
    out = subprocess.run(["docker", *args], check=True, capture_output=True, text=True)
    return out.stdout.strip()


@pytest.fixture
def redis_name(need_docker: None) -> Iterator[str]:
    name = f"atlas-gw-test-redis-{uuid.uuid4().hex[:8]}"
    _docker("run", "-d", "--name", name, REDIS_IMAGE, "redis-server", "--requirepass", PASSWORD)
    yield name
    subprocess.run(["docker", "rm", "-f", name], capture_output=True)


@pytest.fixture
def pair(tmp_path: Path, redis_name: str) -> Iterator[tuple[Gateway, Gateway]]:
    network_ip = "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}"
    ip = _docker("inspect", "-f", network_ip, redis_name)
    gateways = []
    try:
        for name in ("a", "b"):
            g = Gateway(tmp_path / name)
            g.prepare(GATEWAY_BAN_REDIS=f"redis://:p%40ss@{ip}:6379/2")
            g.start()
            gateways.append(g)
        yield gateways[0], gateways[1]
    finally:
        for g in gateways:
            g.stop()


def _login(g: Gateway, account: str, password: str) -> int:
    body = f'{{"account":"{account}","password":"{password}"}}'.encode()
    return g.post(LOGIN, body=body).status


def _until(ok: Callable[[], bool], what: str) -> None:
    """失败是响应发出之后才记的（log 阶段的定时器），等它记上。"""
    deadline = time.time() + 5
    while not ok():
        assert time.time() < deadline, what
        time.sleep(0.05)


def _failures(redis_name: str) -> str:
    keys = _docker(
        "exec", redis_name, "redis-cli", "-a", PASSWORD, "--no-auth-warning", "-n", "2",
        "--scan", "--pattern", "atlas:gateway:sys:login-fail:*",
    )  # fmt: skip
    if not keys:
        return ""
    return _docker(
        "exec", redis_name, "redis-cli", "-a", PASSWORD, "--no-auth-warning", "-n", "2",
        "HGETALL", keys.splitlines()[0],
    )  # fmt: skip


def test_two_gateways_count_together(pair: tuple[Gateway, Gateway], redis_name: str) -> None:
    a, b = pair
    # 账号阈值 2：两台各失败一次就满了；在哪台上都不能登录
    assert _login(a, "zhang", "bad") == 401
    _until(lambda: "/zhang" in _failures(redis_name), "第一次失败没记上")
    assert _login(b, "zhang", "bad") == 401
    _until(lambda: _login(a, "zhang", "good") == 403, "第二次失败没封")
    assert _login(b, "zhang", "good") == 403
    assert _login(a, "li", "good") == _login(b, "li", "good") == 200
    # IP 阈值 3：第三次失败封这个 IP
    assert _login(b, "wang", "bad") == 401
    _until(lambda: _login(a, "li", "good") == 403, "IP 没封")

    listed = b.admin("GET", "/bans").json()
    assert listed["shared"] == "ok"
    assert sorted(x.get("account", "") for x in listed["bans"]) == ["", "/zhang"]
    assert all(x["minutes_left"] == 2 for x in listed["bans"])

    # 在一台上解封，两台都解了，计数也清了
    ip = listed["bans"][0]["ip"]
    assert a.admin("DELETE", f"/bans/{ip}").json() == {"ip": ip, "was_banned": True}
    assert b.admin("GET", "/bans").json()["bans"] == []
    assert _login(b, "zhang", "good") == 200
    assert _failures(redis_name) == ""

    # Redis 停了：登录照常、不卡；各台退回本机计数，封的只是自己这台
    _docker("stop", "-t", "0", redis_name)
    started = time.time()
    assert _login(a, "zhang", "good") == 200
    assert time.time() - started < 2
    assert _login(a, "zhang", "bad") == _login(a, "zhang", "bad") == 401
    _until(lambda: _login(a, "zhang", "good") == 403, "本机计数没接上")
    assert _login(b, "zhang", "good") == 200
    listed = a.admin("GET", "/bans").json()
    assert listed["shared"] == "down" and [x["account"] for x in listed["bans"]] == ["/zhang"]


def test_the_password_file_is_private(tmp_path: Path) -> None:
    g = Gateway(tmp_path)
    g.prepare(GATEWAY_BAN_REDIS="redis://:p%40ss@10.43.0.9:6379")
    assert (tmp_path / "out" / "gateway.json").stat().st_mode & 0o777 == 0o600
