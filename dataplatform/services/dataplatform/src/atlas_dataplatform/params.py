"""系统参数：settings.py 的 param 字段，运营人员在运营中心改（/ops/v1/configs）。"""

from __future__ import annotations

from atlas_appconfig import param_keys

from .settings import PlatformSettings

__all__ = ["CONFIG_KEYS"]

CONFIG_KEYS = param_keys(PlatformSettings)
