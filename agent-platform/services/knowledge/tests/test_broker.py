"""Celery 任务队列可以单独放一个 Redis 实例；不配就和 redis_url 同一个。"""

from __future__ import annotations

import os
import subprocess
import sys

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
