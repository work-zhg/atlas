from __future__ import annotations

from atlas_appconfig import param_keys

from .settings import MonitoringSettings

__all__ = ["CONFIG_KEYS"]

CONFIG_KEYS = param_keys(MonitoringSettings)
