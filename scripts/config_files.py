"""各服务的配置文件：按代码生成模板，检查部署用的配置。

    python scripts/config_files.py write    重新生成 config/<服务>.example.yaml
    python scripts/config_files.py check    模板过期、部署配置写错或漏配就失败（CI 跑）

模板列出一个服务的全部部署配置：说明取自设置类里字段上方的 #: 注释，
值是默认值（注释掉的 = 用默认值）。
部署时改的是 deploy/local/config/（见那里的 README.md）；本机开发把模板复制成 config/<服务>.yaml。
"""

from __future__ import annotations

import ast
import importlib
import inspect
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml
from atlas_appconfig import (
    AppSettings,
    ConfigFileError,
    deploy_fields,
    local_only_default,
    params_of,
    read_config,
)
from pydantic import SecretStr
from pydantic.fields import FieldInfo

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "config"
MANIFESTS = ROOT / "deploy/local"
MOUNT = "/etc/atlas-config"

#: 服务 → 设置类所在的模块
SERVICES = {
    "agent": "atlas_agent.config",
    "knowledge": "atlas_knowledge.settings",
    "memory": "atlas_memory.settings",
    "skill": "atlas_skill.settings",
    "mcpgateway": "atlas_mcpgateway.settings",
    "modelgateway": "atlas_modelgateway.settings",
    "devicegw": "atlas_devicegw.settings",
    "usercenter": "atlas_usercenter.settings",
    "teamflow": "atlas_teamflow.settings",
    "opscenter": "atlas_opscenter.settings",
    "kms": "atlas_kms.settings",
    "coderepo": "atlas_coderepo.settings",
    "report": "atlas_report.settings",
    "dataplatform": "atlas_dataplatform.settings",
}

#: 没有默认值的字段在模板里给的本机开发的值
LOCAL_VALUES = {
    ("agent", "database_url"): "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas",
    ("agent", "redis_url"): "redis://localhost:6380/0",
}


def settings_class(name: str) -> type[AppSettings]:
    module = importlib.import_module(SERVICES[name])
    return next(
        v
        for v in vars(module).values()
        if isinstance(v, type) and issubclass(v, AppSettings) and v.config_name == name
    )


def is_secret(key: str, info: FieldInfo) -> bool:
    """SecretStr，或者按名字看就是密钥、令牌、带口令的代理地址（有几个历史上声明成 str / dict）。"""
    if "SecretStr" in str(info.annotation) or info.annotation is SecretStr:
        return True
    return re.search(r"(_keys?|_token)$|^egress_proxy$", key) is not None


def comments(cls: type[AppSettings]) -> dict[str, list[str]]:
    """字段 → 它上方的 #: 注释。"""
    source, _ = inspect.getsourcelines(cls)
    text = inspect.cleandoc("\n" + "".join(source))
    lines = text.splitlines()
    body = ast.parse(text).body[0]
    assert isinstance(body, ast.ClassDef)
    out: dict[str, list[str]] = {}
    for node in body.body:
        if not (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)):
            continue
        above: list[str] = []
        i = node.lineno - 2
        while i >= 0 and lines[i].strip().startswith("#:"):
            above.insert(0, lines[i].strip().removeprefix("#:").removeprefix(" "))
            i -= 1
        out[node.target.id] = above
    return out


def _default(info: FieldInfo) -> Any:
    value = info.get_default(call_default_factory=True)
    if isinstance(value, SecretStr):
        value = value.get_secret_value()
    if isinstance(value, Path):
        value = str(value.relative_to(ROOT)) if value.is_relative_to(ROOT) else str(value)
    return value


def _line(key: str, value: Any) -> str:
    shown = "" if value is None or value == "" else json.dumps(value, ensure_ascii=False)
    return f"{key}: {shown}".rstrip()


def template(name: str) -> str:
    cls = settings_class(name)
    notes = comments(cls)
    out = [
        f"# {name} 的部署配置模板。由 scripts/config_files.py 按代码生成，不要手改。",
        f"# 本机开发：复制成 config/{name}.yaml 再改。集群：改 deploy/local/config/{name}.yaml。",
        "# 注释掉的项 = 用这里写的默认值；标「必填」的，集群里不写服务起不来。",
        "# 不在这里的是系统参数，在运营中心改。",
    ]
    fields = deploy_fields(cls)
    plain = {k: v for k, v in fields.items() if not is_secret(k, v)}
    secret = {k: v for k, v in fields.items() if is_secret(k, v)}
    for key, info in plain.items():
        required = info.is_required() or (local_only_default(info) and key.endswith("_url"))
        out += ["", *(f"# {line}".rstrip() for line in notes.get(key, []))]
        if required:
            out.append("# 【必填】")
            out.append(_line(key, LOCAL_VALUES.get((name, key)) or _default(info)))
        else:
            out.append(f"# {_line(key, _default(info))}")
    if secret:
        out += ["", "# ── 机密：集群里由 K8s Secret 挂成文件，不写进配置文件；本机可以写在这里 ──"]
        for key, info in secret.items():
            out += ["", *(f"# {line}".rstrip() for line in notes.get(key, []))]
            out.append(f"# {_line(key, _default(info))}")
    return "\n".join(out) + "\n"


# ── 检查部署配置 ──


class _Strict(yaml.SafeLoader):
    """重复的键报错（PyYAML 默认悄悄取最后一个）。"""


def _no_duplicates(loader: _Strict, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
    keys = [loader.construct_object(k, deep=True) for k, _ in node.value]  # type: ignore[no-untyped-call]
    repeated = {k for k in keys if keys.count(k) > 1}
    if repeated:
        raise yaml.YAMLError(f"第 {node.start_mark.line + 1} 行起有重复的键：{sorted(repeated)}")
    return loader.construct_mapping(node, deep=True)


_Strict.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicates)


def _rendered(path: Path) -> str:
    """apply.sh 会替换的占位换成样例值，只为了能按类型校验。"""
    samples = {"__PUBLIC_HTTPS__": "true", "__PLATFORM_NETWORKS__": '["10.0.0.0/8"]'}
    text = path.read_text(encoding="utf-8")
    return re.sub(r"__[A-Z_]+__", lambda m: samples.get(m[0], "example"), text)


def check_deployment() -> list[str]:
    problems: list[str] = []
    used: set[str] = set()
    for manifest in sorted(MANIFESTS.glob("[0-9]*.yaml")):
        text = manifest.read_text(encoding="utf-8")
        try:
            docs = [d for d in yaml.load_all(text, _Strict) if d]
        except yaml.YAMLError as exc:
            problems.append(f"{manifest.name}：{exc}")
            continue
        for doc in docs:
            if doc["kind"] == "Deployment":
                problems += _check_pod(manifest.name, doc, used)
    have = {p.name for p in (MANIFESTS / "config").glob("*.yaml")}
    problems += [f"deploy/local/config/{n} 没有清单在用" for n in sorted(have - used)]
    return problems


def _check_pod(manifest: str, doc: dict[str, Any], used: set[str]) -> list[str]:
    where = f"{manifest} 的 {doc['metadata']['name']}"
    spec = doc["spec"]["template"]["spec"]
    containers = [*spec.get("initContainers", []), *spec["containers"]]
    ours = [c for c in containers if c["image"] == "atlas-app:dev"]
    if not ours:
        return []
    problems = [
        f"{where}：容器 {c['name']} 没有挂 {MOUNT}"
        for c in ours
        if MOUNT not in {m["mountPath"] for m in c.get("volumeMounts", [])}
    ]
    volume = next((v for v in spec.get("volumes", []) if v["name"] == "config"), None)
    if volume is None:
        return [*problems, f"{where}：没有 config 卷"]

    files: list[str] = []
    secrets: set[str] = set()
    for source in volume["projected"]["sources"]:
        [(_, body)] = source.items()
        for item in body["items"]:
            path = item["path"]
            if ".secrets/" in path:
                secrets.add(path)
            else:
                files.append(path)
                if item["key"] != path or not (MANIFESTS / "config" / path).is_file():
                    problems.append(f"{where}：没有配置文件 {path}")
    used.update(files)
    name = files[0].removesuffix(".yaml")
    cls = settings_class(name)
    fields = deploy_fields(cls)
    with tempfile.TemporaryDirectory() as tmp:
        for path in files:
            (Path(tmp) / path).write_text(_rendered(MANIFESTS / "config" / path), encoding="utf-8")
        try:
            values = read_config(Path(tmp), name, fields, {s.field: s.name for s in params_of(cls)})
        except ConfigFileError as exc:
            return [*problems, f"{where}：{exc}"]
    given = set(values)
    for path in secrets:
        folder, field = path.split("/")
        if folder != f"{name}.secrets" or field not in fields:
            problems.append(f"{where}：机密 {path} 不对应任何设置")
        given.add(field)
    for field, info in fields.items():
        needed = info.is_required() or (local_only_default(info) and field.endswith("_url"))
        if needed and field not in given:
            problems.append(f"{where}：缺必填项 {field}")
        if is_secret(field, info) and field in values:
            problems.append(f"{where}：{field} 是机密，不能写在配置文件里")
    try:
        cls.model_validate({k: v for k, v in _by_alias(cls, values).items()})
    except ValueError as exc:
        problems.append(f"{where}：{exc}")
    return problems


def _by_alias(cls: type[AppSettings], values: dict[str, Any]) -> dict[str, Any]:
    from pydantic import AliasChoices

    out = {}
    for key, value in values.items():
        alias = cls.model_fields[key].validation_alias
        out[str(alias.choices[0]) if isinstance(alias, AliasChoices) else key] = value
    return out


def main(argv: list[str]) -> int:
    if argv not in (["write"], ["check"]):
        print(__doc__)
        return 2
    problems = []
    for name in SERVICES:
        path, text = TEMPLATES / f"{name}.example.yaml", template(name)
        if argv == ["write"]:
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")
        elif not path.is_file() or path.read_text(encoding="utf-8") != text:
            problems.append(f"config/{path.name} 过期了：跑 make config")
    if argv == ["check"]:
        problems += check_deployment()
    print("\n".join(problems) or "配置文件：没有问题")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
