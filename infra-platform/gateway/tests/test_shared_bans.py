"""两台网关合起来数登录失败：共用一个 Redis（假的）；Redis 停了各数各的，登录照常。"""

from __future__ import annotations

from pathlib import Path

import pytest
import redis
from fake_ngx import RedisHosts
from gw_harness import CLIENT_IP, Gateway

HOST, PORT, DB = "10.43.0.9", 6379, 2
LOGIN = "/uc/api/v1/auth/login"
FAILURES = f"atlas:gateway:sys:login-fail:{CLIENT_IP}"


@pytest.fixture
def hosts() -> RedisHosts:
    found = RedisHosts()
    found.add(HOST, PORT, "p@ss")
    return found


def _gateway(root: Path, hosts: RedisHosts, password: str = "p%40ss") -> Gateway:
    g = Gateway(root, hosts)
    g.prepare(GATEWAY_BAN_REDIS=f"redis://:{password}@{HOST}:{PORT}/{DB}")
    g.start()
    return g


def _login(g: Gateway, account: str, password: str) -> int:
    body = f'{{"account":"{account}","password":"{password}"}}'.encode()
    return g.post(LOGIN, body=body).status


def test_two_gateways_count_together(tmp_path: Path, hosts: RedisHosts) -> None:
    a, b = (_gateway(tmp_path / name, hosts) for name in ("a", "b"))
    store = redis.Redis(HOST, PORT, db=DB)
    # 账号阈值 2：两台各失败一次就满了；在哪台上都不能登录
    assert _login(a, "zhang", "bad") == 401
    assert store.hexists(FAILURES, "/zhang")
    assert _login(b, "zhang", "bad") == 401
    assert _login(a, "zhang", "good") == _login(b, "zhang", "good") == 403
    assert _login(a, "li", "good") == _login(b, "li", "good") == 200
    # IP 阈值 3：第三次失败封这个 IP
    assert _login(b, "wang", "bad") == 401
    assert _login(a, "li", "good") == 403

    listed = b.admin("GET", "/bans").json()
    assert listed["shared"] == "ok"
    assert sorted(x.get("account", "") for x in listed["bans"]) == ["", "/zhang"]
    assert all(x["minutes_left"] == 2 for x in listed["bans"])

    # 在一台上解封，两台都解了，计数也清了
    assert a.admin("DELETE", f"/bans/{CLIENT_IP}").json() == {"ip": CLIENT_IP, "was_banned": True}
    assert b.admin("GET", "/bans").json()["bans"] == []
    assert _login(b, "zhang", "good") == 200
    assert not store.exists(FAILURES)

    # Redis 停了：登录照常；各台退回本机计数，封的只是自己这台
    hosts.down(HOST, PORT)
    assert _login(a, "zhang", "good") == 200
    assert _login(a, "zhang", "bad") == _login(a, "zhang", "bad") == 401
    assert _login(a, "zhang", "good") == 403
    assert _login(b, "zhang", "good") == 200
    listed = a.admin("GET", "/bans").json()
    assert listed["shared"] == "down" and [x["account"] for x in listed["bans"]] == ["/zhang"]


def test_a_wrong_password_falls_back_to_local_counts(tmp_path: Path, hosts: RedisHosts) -> None:
    g = _gateway(tmp_path, hosts, password="wrong")
    assert _login(g, "zhang", "bad") == _login(g, "zhang", "bad") == 401
    assert _login(g, "zhang", "good") == 403
    assert g.admin("GET", "/bans").json()["shared"] == "down"
    assert any("WRONGPASS" in line for line in g.lua.logs)


def test_the_password_file_is_private(tmp_path: Path) -> None:
    g = Gateway(tmp_path)
    g.prepare(GATEWAY_BAN_REDIS="redis://:p%40ss@10.43.0.9:6379")
    assert (tmp_path / "out" / "gateway.json").stat().st_mode & 0o777 == 0o600
