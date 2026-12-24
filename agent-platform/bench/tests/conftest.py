"""bench 测试的公共设置。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fake_docker import FakeDocker


@pytest.fixture(autouse=True)
def _short_drain(monkeypatch: pytest.MonkeyPatch) -> None:
    """假 atlas-server 的事件流不发终止事件：收尾时不必等满 20 秒。"""
    import atlas_bench.agent.platforms.atlas as mod

    monkeypatch.setattr(mod, "_DRAIN_S", 0.3)


@pytest.fixture
def docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeDocker:
    """评测代码调的 docker 换成假的：命令在临时目录里执行。"""
    fake = FakeDocker(tmp_path / "containers")
    fake.install(monkeypatch)
    return fake
