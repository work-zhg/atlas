"""系统参数（config.py 的 param 字段）：不从环境变量读，运营中心改了几秒内生效。"""

from __future__ import annotations

from typing import Any

import pytest
from atlas_agent.config import Settings
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.scheduling import SlotAdmission
from atlas_agent.runtime_config import RuntimeConfig
from atlas_appconfig import LiveParams, params_of


def test_params_ignore_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """运维只管部署配置：MAX_CONCURRENT_RUNS 这类环境变量不再认，部署配置照常读。"""
    monkeypatch.setenv("MAX_CONCURRENT_RUNS", "999")
    monkeypatch.setenv("SANDBOX_ENABLED", "true")
    monkeypatch.setenv("DB_POOL_SIZE", "7")
    settings = Settings()  # type: ignore[call-arg]
    assert settings.max_concurrent_runs == 32
    assert settings.sandbox_enabled is False
    assert settings.db_pool_size == 7


def test_every_param_has_a_grouped_name_and_a_description() -> None:
    specs = params_of(Settings)
    assert len(specs) > 80
    for spec in specs:
        assert "." in spec.name and spec.description, spec.field


@pytest.mark.usefixtures("clean_db")
async def test_a_changed_param_reaches_the_running_process() -> None:
    settings = Settings()  # type: ignore[call-arg]
    runtime = RuntimeConfig(settings, get_sessionmaker())
    config = runtime.config
    await config.register()
    entry = await config.entry("run.max_concurrent")
    live = LiveParams(settings, config, poll_s=0)
    await live.start()
    admission = SlotAdmission(lambda: settings.max_concurrent_runs)
    before = admission.max_concurrent
    try:
        await config.set("run.max_concurrent", 2, expected_version=entry.item.version, by="ops")
        await live.refresh()
        assert admission.max_concurrent == 2 and before != 2
        assert admission.reserve() and admission.reserve() and not admission.reserve()
        # 不合规的值改不进去（字段上的 ge=0）
        with pytest.raises(Exception, match="不合规"):
            await config.set(
                "run.max_concurrent", -1, expected_version=entry.item.version + 1, by="ops"
            )
    finally:
        current: Any = await config.entry("run.max_concurrent")
        await config.set(
            "run.max_concurrent", None, expected_version=current.item.version, by="ops"
        )


class _Preloaded(Exception):
    pass


def test_cli_commands_read_params_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """命令行（kms-migrate、service-model……）和 serve 一样先读库里的系统参数，否则 KMS、模型平台的
    地址都是代码默认值 127.0.0.1（12-20 部署时 kms-migrate 就这样连不上 KMS）。params 自己不读。"""
    from atlas_agent.__main__ import main
    from atlas_servicekit import service

    def preload(*_: Any) -> None:
        raise _Preloaded

    monkeypatch.setattr(service, "preload", preload)
    with pytest.raises(_Preloaded):
        main(["kms-migrate"])
    with pytest.raises(_Preloaded):
        main(["service-model", "list"])
    assert main(["params", "list"]) == 0
