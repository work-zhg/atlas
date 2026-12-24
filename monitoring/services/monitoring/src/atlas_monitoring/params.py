"""系统参数：settings.py 的 param 字段，运营人员在监控告警的运营应用里改（/ops/v1/configs）。"""

from __future__ import annotations

from atlas_appconfig import param_keys

from .settings import MonitoringSettings

__all__ = ["CONFIG_KEYS"]

CONFIG_KEYS = param_keys(MonitoringSettings)
