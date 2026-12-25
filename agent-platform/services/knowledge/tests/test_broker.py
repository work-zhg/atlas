from __future__ import annotations

import os
import socketserver
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import ClassVar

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
    c.default_channel.client.ping()
"""


class _Commands(socketserver.StreamRequestHandler):
    seen: ClassVar[list[list[str]]] = []

    def handle(self) -> None:
        while line := self.rfile.readline():
            words = []
            for _ in range(int(line[1:])):
                size = int(self.rfile.readline()[1:])
                words.append(self.rfile.read(size + 2)[:-2].decode())
            self.seen.append(words)
            self.wfile.write(b"+PONG\r\n" if words[0] == "PING" else b"+OK\r\n")


@pytest.fixture
def broker() -> Iterator[str]:
    _Commands.seen.clear()
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Commands) as server:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"redis://127.0.0.1:{server.server_address[1]}/15"
        server.shutdown()


def test_broker_logs_in_with_the_mounted_account(tmp_path: Path, broker: str) -> None:
    folder = tmp_path / "knowledge.secrets"
    folder.mkdir()
    (folder / "redis_user").write_text("kb-broker")
    (folder / "redis_password").write_text("s3cret-word")
    (tmp_path / "knowledge.yaml").write_text(
        f"redis_url: {broker}\n"
        "database_url: postgresql+asyncpg://unit-test.invalid/atlas_test\n"
        "qdrant_url: http://unit-test.invalid:6333\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", _LOGIN.format(folder=str(tmp_path))],
        env={k: v for k, v in os.environ.items() if not k.startswith("ATLAS_KB_")},
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stderr[-2000:]
    assert ["AUTH", "kb-broker", "s3cret-word"] in _Commands.seen
    assert "s3cret-word" not in out.stdout.strip().splitlines()[-1]
