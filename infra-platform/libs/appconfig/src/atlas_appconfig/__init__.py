"""应用配置（c4-model/infra-platform/code-appconfig.html）：嵌入宿主应用的、带类型、带版本、可回滚的业务参数。

    MAX_PODS = ConfigKey("sandbox.max_pods", int, default=10, description="每人同时几个沙箱")
    config = AppConfig(sessions, [MAX_PODS])
    await config.register()                 # 宿主 lifespan 里一次
    limit = await config.get(MAX_PODS)      # 每次查库，不缓存
    app.include_router(ConfigRoutes(config, guard).router)

两种作用域：系统参数（默认，只有运营中心能改）；租户设置（scope=ConfigScope.TENANT，每个租户一份，
按本租户的值 → 系统值 → 默认值取，读的时候要给 tenant_uuid）。

服务设置里的业务参数用 param() 声明、交给 LiveParams（live.py）：不读环境变量，改了几秒内生效。

不管的事：连自己的库、密钥这类部署配置放配置文件（config_file.py）；值是明文，不能存机密；
没有按用户的配置。
"""

from .config_file import ConfigFileError, config_dir, local_only_default, read_config
from .key import ConfigKey, ConfigScope
from .live import (
    AppSettings,
    LiveParams,
    ParamSpec,
    bootstrap_only,
    code_default,
    deploy_fields,
    param,
    param_keys,
    params_command,
    params_of,
    preload,
)
from .migrate import SCHEMA, downgrade, upgrade
from .model import ConfigItem, ConfigRevision, VersionConflict
from .routes import ConfigGuard, ConfigRoutes, TenantConfigGuard
from .service import AppConfig, ConfigEntry, ScopeMismatch, TypeChanged, UnknownKey
from .types import TypeMismatch, ValueKind, ValueType

__all__ = [
    "SCHEMA",
    "AppConfig",
    "AppSettings",
    "ConfigEntry",
    "ConfigFileError",
    "ConfigGuard",
    "ConfigItem",
    "ConfigKey",
    "ConfigRevision",
    "ConfigRoutes",
    "ConfigScope",
    "LiveParams",
    "ParamSpec",
    "ScopeMismatch",
    "TenantConfigGuard",
    "TypeChanged",
    "TypeMismatch",
    "UnknownKey",
    "ValueKind",
    "ValueType",
    "VersionConflict",
    "bootstrap_only",
    "code_default",
    "config_dir",
    "deploy_fields",
    "downgrade",
    "local_only_default",
    "param",
    "param_keys",
    "params_command",
    "params_of",
    "preload",
    "read_config",
    "upgrade",
]
