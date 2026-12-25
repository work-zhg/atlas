from __future__ import annotations

from pathlib import Path

import pytest
from fake_docker import FakeDocker


@pytest.fixture(autouse=True)
def _short_drain(monkeypatch: pytest.MonkeyPatch) -> None:
    import atlas_bench.agent.platforms.atlas as mod

    monkeypatch.setattr(mod, "_DRAIN_S", 0.3)


@pytest.fixture
def docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeDocker:
    fake = FakeDocker(tmp_path / "containers")
    fake.install(monkeypatch)
    return fake
