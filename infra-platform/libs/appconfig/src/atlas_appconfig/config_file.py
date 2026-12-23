"""部署配置从文件读（相当于 Spring 的 application.yml），不用一个个配环境变量。

    <配置目录>/<服务>.yaml            全部非机密的部署配置，字段名就是 Settings 里的名字
    <配置目录>/<服务>-*.yaml          可选，按文件名顺序覆盖上一份（比如 worker 的线程数）
    <配置目录>/<服务>.secrets/<字段>   机密，一个文件一个值（K8s Secret 挂载成文件）

配置目录：集群里是 /etc/atlas-config，存在就用它；否则是仓库根的 config/（本机开发，不入库，
模板 config/<服务>.example.yaml 由 scripts/config_files.py 按代码生成）。

★ 写错当场报错，服务起不来：没有这个字段、是系统参数（归运营中心管）、不是一个映射。
★ 集群里漏配也报错：没配的地址不会悄悄用代码里指向 localhost 的默认值，漏的一次列全。
★ 先后：构造时传的 > 环境变量 > 机密文件 > YAML > .env > 代码默认值。环境变量仍然认（测试、临时
  覆盖），但部署不需要它。
"""

from __future__ import annotations

import difflib
import json
import types
import typing
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import AliasChoices, SecretStr
from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource

__all__ = [
    "DEPLOYED_DIR",
    "ConfigFileError",
    "ConfigFileSource",
    "config_dir",
    "local_only_default",
    "read_config",
]

#: 集群里挂载配置的目录（deploy/local/*.yaml 的 projected 卷）
DEPLOYED_DIR = Path("/etc/atlas-config")
_LOCAL_HOSTS = ("//localhost", "//127.0.0.1", "@localhost", "@127.0.0.1")


class ConfigFileError(ValueError):
    """配置文件有问题：文案给部署的人看，说清楚哪个文件、哪一项、怎么改。"""


def config_dir() -> Path | None:
    if DEPLOYED_DIR.is_dir():
        return DEPLOYED_DIR
    root = next((p for p in Path(__file__).resolve().parents if (p / "uv.lock").is_file()), None)
    return root / "config" if root else None


def _aliases(info: FieldInfo) -> list[str]:
    alias = info.validation_alias
    if isinstance(alias, AliasChoices):
        return [c for c in alias.choices if isinstance(c, str)]
    return [alias] if isinstance(alias, str) else []


def _is_text(annotation: Any) -> bool:
    """str、SecretStr、或它们加 None。★ 只拆联合类型：dict[str, str] 不是文本。"""
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        return any(_is_text(a) for a in typing.get_args(annotation) if a is not type(None))
    return annotation in (str, SecretStr)


def local_only_default(info: FieldInfo) -> bool:
    """默认值是本机开发的地址：集群里必须明确配。"""
    default = info.default
    return isinstance(default, str) and any(h in default for h in _LOCAL_HOSTS)


def read_config(
    directory: Path, name: str, fields: Mapping[str, FieldInfo], params: Mapping[str, str]
) -> dict[str, Any]:
    """读一个服务的配置文件和机密文件 → {字段名: 值}。fields 是部署配置的字段，
    params 是系统参数的 {字段名: 应用配置里的 key}（只为了报错时说清楚）。空值当没配。"""
    values: dict[str, Any] = {}
    main = directory / f"{name}.yaml"
    overlays = sorted(directory.glob(f"{name}-*.yaml"))
    for path in [*([main] if main.is_file() else []), *overlays]:
        try:
            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ConfigFileError(f"{path} 不是合法的 YAML：{exc}") from exc
        if loaded is None:
            continue
        if not isinstance(loaded, dict):
            raise ConfigFileError(f"{path} 要写成「字段名: 值」")
        problems = [_unknown(str(k), fields, params) for k in loaded if k not in fields]
        if problems:
            raise ConfigFileError(f"{path}：{'；'.join(problems)}")
        values.update({k: v for k, v in loaded.items() if v is not None})

    secrets = directory / f"{name}.secrets"
    if secrets.is_dir():
        for path in sorted(secrets.iterdir()):
            if path.name.startswith(".") or not path.is_file():  # K8s 挂载的 ..data 之类
                continue
            if path.name not in fields:
                raise ConfigFileError(f"{path}：{_unknown(path.name, fields, params)}")
            text = path.read_text(encoding="utf-8").strip()
            if _is_text(fields[path.name].annotation):
                values[path.name] = text
            elif text:
                try:
                    values[path.name] = json.loads(text)
                except json.JSONDecodeError as exc:
                    # ★ 不带原文：这里面是机密
                    raise ConfigFileError(f"{path} 要是 JSON（第 {exc.lineno} 行）") from None
    return values


def _unknown(key: str, fields: Mapping[str, FieldInfo], params: Mapping[str, str]) -> str:
    if key in params:
        return f"{key} 是系统参数（{params[key]}），在运营中心改，不写在这里"
    near = difflib.get_close_matches(key, fields, n=1)
    return f"没有 {key} 这一项" + (f"，是不是 {near[0]}？" if near else "")


class ConfigFileSource(PydanticBaseSettingsSource):
    """pydantic-settings 的一个来源：放在环境变量之后、.env 之前。"""

    def __init__(
        self,
        settings_cls: type[BaseSettings],
        name: str,
        fields: Mapping[str, FieldInfo],
        params: Mapping[str, str],
        dotenv: PydanticBaseSettingsSource,
    ) -> None:
        super().__init__(settings_cls)
        self._name = name
        self._fields = fields
        self._params = params
        self._dotenv = dotenv

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        directory = config_dir()
        if directory is None or not directory.is_dir():
            return {}
        values = read_config(directory, self._name, self._fields, self._params)
        given = {str(k).lower() for k in self.current_state}

        def names(field: str) -> list[str]:
            return [field, *_aliases(self._fields[field])]

        def has(field: str) -> bool:
            return any(n.lower() in given for n in names(field))

        if directory == DEPLOYED_DIR:
            env_file = {str(k).lower() for k in self._dotenv()}
            missing = [
                f
                for f, info in self._fields.items()
                if (info.is_required() or (local_only_default(info) and f.endswith("_url")))
                and f not in values
                and not has(f)
                and not any(n.lower() in env_file for n in names(f))
            ]
            if missing:
                raise ConfigFileError(
                    f"{directory / self._name}.yaml 缺这些必填项：{'、'.join(missing)}"
                )
        # 有别名的字段用第一个别名交出去：校验时按别名的先后取，否则 .env 里的别名会盖过文件
        return {(_aliases(self._fields[f]) or [f])[0]: v for f, v in values.items() if not has(f)}
