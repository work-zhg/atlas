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
    extra: dict[str, Any] = {_MARK: {"name": name, "description": description, "restart": restart}}
    return Field(default, json_schema_extra=extra, **field)


_CODE_DEFAULT = "atlas_appconfig_code_default"


def code_default(default: Any, **field: Any) -> Any:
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
    def __init__(self, inner: PydanticBaseSettingsSource, skip: frozenset[str]) -> None:
        super().__init__(inner.settings_cls)
        self._inner = inner
        self._skip = skip

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return self._inner.get_field_value(field, field_name)

    def __call__(self) -> dict[str, Any]:
        return {k: v for k, v in self._inner().items() if k not in self._skip}


def deploy_fields(settings_cls: type[BaseSettings]) -> dict[str, FieldInfo]:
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
                    continue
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
