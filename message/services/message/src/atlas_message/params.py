from __future__ import annotations

from atlas_appconfig import param_keys

from .settings import MessageSettings

__all__ = ["CONFIG_KEYS"]

CONFIG_KEYS = [*param_keys(MessageSettings)]
