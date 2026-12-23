"""Celery 任务队列可以单独放一个 Redis 实例；不配就和 redis_url 同一个。"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

_PRINT = """
from atlas_knowledge.tasks.celery_app import celery_app
print(celery_app.conf.broker_url)
"""


@pytest.mark.parametrize(
    ("broker", "expected"),
    [("", "redis://cache:6379/3"), ("redis://queue:6379/0", "redis://queue:6379/0")],
)
def test_broker_can_live_on_its_own_instance(broker: str, expected: str) -> None:
    # 另起进程：broker 在模块导入时就定了
    env = {
        **os.environ,
        "ATLAS_KB_REDIS_URL": "redis://cache:6379/3",
        "ATLAS_KB_CELERY_BROKER_URL": broker,
    }
    out = subprocess.run(
        [sys.executable, "-c", _PRINT], env=env, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip().splitlines()[-1] == expected


_LOGIN = """
from pathlib import Path
from atlas_appconfig import config_file
config_file.DEPLOYED_DIR = Path({folder!r})
from atlas_knowledge.tasks.celery_app import celery_app
print(celery_app.conf.broker_url)
with celery_app.connection_for_write() as c:
    print(c.default_channel.client.execute_command("ACL", "WHOAMI").decode())
"""


def test_broker_logs_in_with_the_mounted_account(tmp_path: Path) -> None:
    """换口令以后新建的连接要用新的：账号口令不写进 broker 地址，连接时现读。"""
    from redis import Redis

    name, password = f"broker-test-{secrets.token_hex(4)}", secrets.token_hex(8)
    folder = tmp_path / "knowledge.secrets"
    folder.mkdir()
    (folder / "redis_user").write_text(name)
    (folder / "redis_password").write_text(password)
    (tmp_path / "knowledge.yaml").write_text(
        "redis_url: redis://localhost:6380/15\n"
        "database_url: postgresql+asyncpg://localhost:5433/atlas_test\n"
        "qdrant_url: http://localhost:6333\n"
    )
    admin = Redis.from_url("redis://localhost:6380/15")
    admin.execute_command("ACL", "SETUSER", name, "on", "+@all", "allkeys", f">{password}")
    env = {k: v for k, v in os.environ.items() if not k.startswith("ATLAS_KB_")}
    try:
        out = subprocess.run(
            [sys.executable, "-c", _LOGIN.format(folder=str(tmp_path))],
            env=env,
            capture_output=True,
            text=True,
        )
    finally:
        admin.execute_command("ACL", "DELUSER", name)
        admin.close()
    assert out.returncode == 0, out.stderr[-2000:]
    url, who = out.stdout.strip().splitlines()[-2:]
    assert who == name
    assert password not in url
