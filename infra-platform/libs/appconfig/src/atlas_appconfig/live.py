"""把服务的设置（pydantic-settings 的 Settings 类）里的业务参数交给应用配置。

不读环境变量，改了不用重启。

    class Settings(AppSettings):                                   # param 字段不读环境变量
        config_name = "myapp"                                     # 配置文件 myapp.yaml
        database_url: str = "…"                                   # 部署配置：配置文件 / K8s Secret
        max_concurrent_runs: int = param(32, name="run.max_concurrent", description="…")

    config = AppConfig(sessions, [*own_keys, *param_keys(Settings)])
    live = LiveParams(settings, config)
    await live.start()                 # lifespan：登记、读一次、之后每隔几秒看一眼有没有改过
    settings.max_concurrent_runs       # 用的时候照常读字段：运营中心改了，几秒后这里就是新值

★ 谁管什么：配置文件（config_file.py）只放运维管的、和安全有关的（连自己的库、口令和密钥）；
  其余是应用的系统配置，用 param() 声明，值在应用配置里（运营中心「系统参数」改）。
  param 字段一律不从配置文件、环境变量读（bootstrap_only）。
★ 生效：读字段是内存里的值，不查库。LiveParams 每 poll_s 秒用一条很小的查询看系统参数有没有改过
  （行数 + 最后修改时间），改过就整份重读、把改了的字段写回 settings。
★ restart=True 的参数是进程启动时就用掉的（连接池大小、建好就不再变的客户端）：只在启动时读，
  之后改了要重启才生效，管理界面上标「重启生效」。
★ 值的校验：类型按应用配置的规则（str、int、float、bool、list、dict），字段上的其余约束（Literal、
  ge / le……）在保存时按字段的 pydantic 规则再查一遍（ConfigKey.check），不合规的改不进去。
★ 默认值是代码里的默认值；库里的值为空 = 用默认值。启动时库里没值的字段不动（测试直接改 settings 的
  字段也照样有效），之后「恢复默认」时写回代码默认值。
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import logging
import sys
import types
import typing
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from pydantic import Field, TypeAdapter
from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource

from .config_file import ConfigFileSource
from .key import ConfigKey
from .service import AppConfig

__all__ = [
    "AppSettings",
    "LiveParams",
    "ParamSpec",
    "bootstrap_only",
    "code_default",
    "deploy_fields",
    "param",
    "param_keys",
    "params_of",
]

logger = logging.getLogger(__name__)

_MARK = "atlas_appconfig"


@dataclass(frozen=True)
class ParamSpec:
    """一个交给应用配置的设置字段。"""

    field: str
    name: str
    description: str
    restart: bool
    default: Any
    annotation: Any


def param(
    default: Any,
    *,
    name: str,
    description: str,
    restart: bool = False,
    **field: Any,
) -> Any:
    """声明一个交给应用配置的设置字段（用在 Settings 类里代替默认值）。

    name 是应用配置里的 key（按前缀分组，如 run.max_concurrent）；description 是给运营看的说明，
    要写清楚含义和单位；restart=True 表示启动时读一次、改了要重启。其余参数原样交给
    pydantic 的 Field
    （ge、le 这类约束在保存时一起校验）。
    """
    extra: dict[str, Any] = {_MARK: {"name": name, "description": description, "restart": restart}}
    return Field(default, json_schema_extra=extra, **field)


#: code_default() 的标记：字段不交给应用配置，只是不从环境变量读
_CODE_DEFAULT = "atlas_appconfig_code_default"


def code_default(default: Any, **field: Any) -> Any:
    """不从环境变量读的普通字段：通常是宿主自己声明的应用配置 key 的代码默认值。

    宿主把它当默认值交给自己的 ConfigKey（比如租户设置）；测试可以构造 Settings 时传。
    """
    return Field(default, json_schema_extra={_CODE_DEFAULT: True}, **field)


def _code_default(info: FieldInfo) -> bool:
    extra = info.json_schema_extra
    return isinstance(extra, Mapping) and bool(extra.get(_CODE_DEFAULT))


def _mark(info: FieldInfo) -> Mapping[str, Any] | None:
    extra = info.json_schema_extra
    if isinstance(extra, Mapping):
        mark = extra.get(_MARK)
        if isinstance(mark, Mapping):
            return mark
    return None


def params_of(settings_cls: type[BaseSettings]) -> list[ParamSpec]:
    """Settings 类里用 param() 声明的字段。"""
    out: list[ParamSpec] = []
    for field_name, info in settings_cls.model_fields.items():
        mark = _mark(info)
        if mark is None:
            continue
        out.append(
            ParamSpec(
                field=field_name,
                name=str(mark["name"]),
                description=str(mark["description"]),
                restart=bool(mark.get("restart")),
                default=info.default,
                annotation=info.annotation,
            )
        )
    return out


def _storage_type(annotation: Any) -> Any:
    """字段的注解 → 应用配置能存的类型：Literal[字符串…] 存成 str，其余原样（不支持的报错）。"""
    if typing.get_origin(annotation) is typing.Literal:
        values = typing.get_args(annotation)
        if values and all(isinstance(v, str) for v in values):
            return str
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        raise TypeError(
            f"param 字段的类型不能是联合类型 {annotation!r}：用空串、0、空列表表示「没有」"
        )
    return annotation


def param_keys(settings_cls: type[BaseSettings]) -> list[ConfigKey[Any]]:
    """Settings 类里 param 字段对应的应用配置 key：和宿主自己的 key 一起交给 AppConfig。"""
    keys: list[ConfigKey[Any]] = []
    for spec in params_of(settings_cls):
        info = settings_cls.model_fields[spec.field]
        adapter: TypeAdapter[Any] = TypeAdapter(
            typing.Annotated[spec.annotation, *info.metadata] if info.metadata else spec.annotation
        )
        keys.append(
            ConfigKey(
                spec.name,
                _storage_type(spec.annotation),
                default=spec.default,
                description=spec.description,
                restart=spec.restart,
                check=adapter.validate_python,
            )
        )
    return keys


class _WithoutParams(PydanticBaseSettingsSource):
    """包一层环境变量 / .env 的来源：param 字段一律不从这里读。"""

    def __init__(self, inner: PydanticBaseSettingsSource, skip: frozenset[str]) -> None:
        super().__init__(inner.settings_cls)
        self._inner = inner
        self._skip = skip

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return self._inner.get_field_value(field, field_name)

    def __call__(self) -> dict[str, Any]:
        return {k: v for k, v in self._inner().items() if k not in self._skip}


def deploy_fields(settings_cls: type[BaseSettings]) -> dict[str, FieldInfo]:
    """部署配置的字段：不归应用配置管、也不是代码默认值的那些。"""
    skip = {s.field for s in params_of(settings_cls)}
    return {
        name: info
        for name, info in settings_cls.model_fields.items()
        if name not in skip and not _code_default(info)
    }


def bootstrap_only(
    settings_cls: type[BaseSettings],
    init_settings: PydanticBaseSettingsSource,
    env_settings: PydanticBaseSettingsSource,
    dotenv_settings: PydanticBaseSettingsSource,
    file_secret_settings: PydanticBaseSettingsSource,
) -> tuple[PydanticBaseSettingsSource, ...]:
    """settings_customise_sources 里用：环境变量、配置文件、.env 只给部署配置的字段。

    param 字段不读。类上有 config_name 就读它的配置文件（先后见 config_file.py）。

    构造时显式传的值（init_settings，测试里用）照常有效。
    """
    fields = deploy_fields(settings_cls)
    skip = frozenset(settings_cls.model_fields) - frozenset(fields)
    dotenv = _WithoutParams(dotenv_settings, skip)
    config_name = getattr(settings_cls, "config_name", "")
    files = (
        (
            ConfigFileSource(
                settings_cls,
                config_name,
                fields,
                {s.field: s.name for s in params_of(settings_cls)},
                dotenv,
            ),
        )
        if config_name
        else ()
    )
    return (
        init_settings,
        _WithoutParams(env_settings, skip),
        *files,
        dotenv,
        _WithoutParams(file_secret_settings, skip),
    )


class AppSettings(BaseSettings):
    """服务的 Settings 继承它：部署配置从 config_name 对应的配置文件读，param 字段只在应用配置里
    （见 bootstrap_only）。"""

    #: 配置文件的名字（config/<它>.yaml）；空 = 不读配置文件
    config_name: ClassVar[str] = ""

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return bootstrap_only(
            settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
        )


class LiveParams:
    """把应用配置里的值写进 settings 的 param 字段，并跟着改动刷新（见模块说明）。"""

    def __init__(
        self,
        settings: BaseSettings,
        config: AppConfig,
        *,
        poll_s: float = 5.0,
        on_change: Callable[[str, Any], None] | None = None,
    ) -> None:
        self._settings = settings
        self._config = config
        self._poll_s = poll_s
        self._on_change = on_change
        self._specs = {s.name: s for s in params_of(type(settings))}
        self._keys = {n: config.keys[n] for n in self._specs if n in config.keys}
        missing = set(self._specs) - set(self._keys)
        if missing:
            raise ValueError(f"这些参数没交给 AppConfig（param_keys）：{sorted(missing)}")
        self._marker: Any = None
        self._task: asyncio.Task[None] | None = None
        self._started = False

    @property
    def specs(self) -> list[ParamSpec]:
        return list(self._specs.values())

    async def start(self) -> None:
        """读一次（库里有值的写进 settings），之后后台每 poll_s 秒看一眼。宿主先 register()。"""
        self._marker = await self._config.marker()
        await self._load(startup=True)
        self._started = True
        if self._poll_s > 0 and self._task is None:
            self._task = asyncio.create_task(self._watch(), name="appconfig-live-params")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
            self._task = None

    async def refresh(self) -> bool:
        """看一眼有没有改过，改过就重读。→ 有没有改过。测试和命令行也可以直接调。"""
        marker = await self._config.marker()
        if marker == self._marker:
            return False
        self._marker = marker
        await self._load(startup=False)
        return True

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(self._poll_s)
            try:
                await self.refresh()
            except Exception:
                logger.warning("读应用配置失败，参数先沿用现在的值", exc_info=True)

    async def _load(self, *, startup: bool) -> None:
        names = list(self._keys)
        stored = await self._config.stored(names)
        for name in names:
            spec = self._specs[name]
            value = stored.get(name)
            if value is None:
                if startup:
                    continue  # 没覆盖：保持 settings 里现在的值（代码默认值，或测试改过的）
                value = spec.default
            if not startup and spec.restart:
                if value != getattr(self._settings, spec.field):
                    logger.info("参数 %s 改了，重启后生效", name)
                continue
            try:
                checked = self._keys[name].check_value(value)
            except Exception:
                logger.error("参数 %s 的值 %r 不合规，沿用现在的值", name, value, exc_info=True)
                continue
            if checked != getattr(self._settings, spec.field):
                object.__setattr__(self._settings, spec.field, checked)
                if not startup:
                    logger.info("参数 %s 改成了 %r", name, checked)
                    if self._on_change is not None:
                        self._on_change(name, checked)


def preload(settings: BaseSettings, database_url: str) -> None:
    """进程启动时同步读一次库里的值，写进 settings 的 param 字段。

    create_app 里就建好的东西（客户端、连接池、并发闸门）要在这之前拿到库里的值；之后由 lifespan
    里的 LiveParams 接着刷新。在另一个线程里跑一个事件循环，所以调用方有没有正在跑的事件循环都行。
    ★ 读不到（库还没迁移、连不上）只记警告、先用代码默认值：lifespan 里登记、LiveParams.start
      还会再读一次；真连不上库，服务本来也起不来。
    """
    specs = params_of(type(settings))
    if not specs:
        return

    async def load() -> dict[str, Any]:
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
        from sqlalchemy.pool import NullPool

        engine = create_async_engine(database_url, poolclass=NullPool)
        try:
            config = AppConfig(async_sessionmaker(engine), param_keys(type(settings)))
            return await config.stored([s.name for s in specs])
        finally:
            await engine.dispose()

    try:
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            stored = pool.submit(asyncio.run, load()).result()
    except Exception:
        logger.warning("启动时读不到应用配置，参数先用代码默认值", exc_info=True)
        return
    keys = {k.name: k for k in param_keys(type(settings))}
    for spec in specs:
        value = stored.get(spec.name)
        if value is None:
            continue
        try:
            object.__setattr__(settings, spec.field, keys[spec.name].check_value(value))
        except Exception:
            logger.error("参数 %s 的值 %r 不合规，用代码默认值", spec.name, value, exc_info=True)


def params_command(
    action: str,
    *,
    settings_cls: type[BaseSettings],
    database_url: str,
    keys: Iterable[ConfigKey[Any]],
    file: str | None = None,
) -> int:
    """各服务命令行的 `params` 子命令（宿主转过来）：

    params list            列出 param 声明的参数：key、默认值、是否重启生效、说明（JSON）
    params seed 文件.json   部署时写初始值 {key: 值}（- = 标准输入）：只写还没覆盖的
                           （AppConfig.seed）
    """
    import json

    if action == "list":
        print(json.dumps(describe_params(params_of(settings_cls)), ensure_ascii=False, indent=2))
        return 0
    if action != "seed" or not file:
        raise SystemExit("用法：params list | params seed 文件.json")
    raw = sys.stdin.read() if file == "-" else Path(file).read_text(encoding="utf-8")
    values = json.loads(raw)
    if not isinstance(values, dict):
        raise SystemExit("初始值文件要是 {key: 值} 的 JSON 对象")

    async def run() -> list[str]:
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
        from sqlalchemy.pool import NullPool

        engine = create_async_engine(database_url, poolclass=NullPool)
        try:
            config = AppConfig(async_sessionmaker(engine), keys)
            await config.register()
            return await config.seed(values)
        finally:
            await engine.dispose()

    written = asyncio.run(run())
    print(f"写入了 {len(written)} 个初始值：{', '.join(written) or '（都已经有值，没写）'}")
    return 0


def describe_params(specs: Iterable[ParamSpec]) -> list[dict[str, Any]]:
    """给文档、命令行看的清单：key、字段、默认值、是否重启生效、说明。"""
    return [
        {
            "key": s.name,
            "field": s.field,
            "default": s.default,
            "restart": s.restart,
            "description": s.description,
        }
        for s in specs
    ]
