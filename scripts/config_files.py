"""各服务的配置文件：按代码生成模板，检查部署用的配置。

    python scripts/config_files.py write    重新生成 config/<服务>.example.yaml
    python scripts/config_files.py check    模板过期、部署配置写错或漏配就失败（CI 跑）

模板列出一个服务的全部部署配置：说明取自设置类里字段上方的 #: 注释，
值是默认值（注释掉的 = 用默认值）。
部署时改的是 deploy/local/config/（见那里的 README.md）；本机开发把模板复制成 config/<服务>.yaml。

检查的是最后交给 K8s 的样子：用部署命令（scripts/release.py）的同一份算法把模板填好再看。
"""

from __future__ import annotations

import ast
import importlib
import inspect
import json
import re
import sys
import tempfile
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from atlas_appconfig import (
    AppSettings,
    ConfigFileError,
    TypeMismatch,
    deploy_fields,
    local_only_default,
    params_of,
    read_config,
)
from pydantic import SecretStr
from pydantic.fields import FieldInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from release import Deployment, HelmError, Service  # noqa: E402

TEMPLATES = ROOT / "config"
DEPLOY = ROOT / "deploy"
#: 占位换成样例值，只为了能按类型校验
SAMPLES = {
    "__HOST_IP__": "example",
    "__PUBLIC_ORIGIN__": "https://example",
    "__PUBLIC_HTTPS__": "true",
    "__PLATFORM_NETWORKS__": '["10.0.0.0/8"]',
}
MOUNT = "/etc/atlas-config"
MIGRATE_MOUNT = "/etc/atlas-migrate"
METRICS_PORT = 9464
#: 模板里只许有这两个环境变量，其余一律写进配置文件：
#: Pod 自己的地址（K8s 填）；补老数据用的企业编号（各服务的迁移脚本共用一个名字，补完就没用了）
ENV_ALLOWED = {"POD_IP", "TENANT_BACKFILL_UUID"}

#: 服务 → 设置类所在的模块
SERVICES = {
    "agent": "atlas_agent.settings",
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
    "monitoring": "atlas_monitoring.settings",
    "logquery": "atlas_logquery.settings",
    "accounts": "atlas_accounts.settings",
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
    """字段 → 它上方的 #: 注释。继承来的字段（服务底座的 ServiceSettings）看声明它的那个类；
    子类只改默认值、没重写注释的，沿用上级的。"""
    out: dict[str, list[str]] = {}
    for klass in reversed(cls.__mro__):
        if issubclass(klass, AppSettings):
            out.update({k: v for k, v in _own_comments(klass).items() if v})
    return out


def _own_comments(cls: type[AppSettings]) -> dict[str, list[str]]:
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


def check_deployment() -> list[str]:
    problems = [f"{path.name}：{e}" for path in _hand_written() if (e := _unreadable(path))]
    if problems:
        return problems
    deployment = Deployment(SAMPLES, manifests=DEPLOY)
    pods: list[tuple[str, str, dict[str, Any]]] = []
    role: dict[str, Any] = {}
    used: set[str] = set()
    for service in deployment.services.values():
        values = deployment.values(service)
        used |= set(values.get("config", {}))
        try:
            objects = deployment.render(service, values)
        except HelmError as exc:
            problems.append(f"{service.name}：{exc}")
            continue
        for doc in objects:
            if pod := _pod_spec(doc):
                where = f"{service.name} 的 {doc['metadata']['name']}"
                problems += _check_limits(where, pod)
                if not service.is_pages:
                    problems += _check_pod(where, doc, pod, service, values)
                    pods.append((where, service.name, pod))
            if doc["kind"] == "Role" and doc["metadata"]["name"] == "atlas-accounts":
                role = doc
    have = {p.name for p in (DEPLOY / "local/config").glob("*.yaml")}
    problems += [f"deploy/local/config/{n} 没有服务在用" for n in sorted(have - used)]
    seeds = {p.stem for p in (DEPLOY / "local/params").glob("*.json")}
    problems += [
        f"deploy/local/params/{n}.json 没有服务在用" for n in sorted(seeds - set(SERVICES))
    ]
    return problems + _check_accounts(deployment, pods, role)


def _hand_written() -> list[Path]:
    """手写的那些：每个服务一份的值，和不归模板管的清单。"""
    return [
        *sorted((DEPLOY / "services").glob("*.yaml")),
        *sorted((DEPLOY / "local").glob("*.yaml")),
    ]


def _unreadable(path: Path) -> str | None:
    try:
        list(yaml.load_all(path.read_text(encoding="utf-8"), _Strict))
    except yaml.YAMLError as exc:
        return str(exc)
    return None


def _config(deployment: Deployment, name: str) -> dict[str, Any]:
    text = (DEPLOY / f"local/config/{name}.yaml").read_text(encoding="utf-8")
    config: dict[str, Any] = yaml.load(deployment.fill(text), _Strict) or {}
    return config


def _pod_spec(doc: dict[str, Any]) -> dict[str, Any] | None:
    spec = doc.get("spec", {})
    if doc["kind"] == "CronJob":
        spec = spec["jobTemplate"]["spec"]
    elif doc["kind"] not in ("Deployment", "Job"):
        return None
    pod: dict[str, Any] = spec["template"]["spec"]
    return pod


def _check_accounts(
    deployment: Deployment, pods: list[tuple[str, str, dict[str, Any]]], role: dict[str, Any]
) -> list[str]:
    """账号清单（accounts.yaml）和各处对得上：服务都有账号、挂的是自己的、账号任务写得了 Secret。"""
    listed: Any = settings_class("accounts").model_validate(_config(deployment, "accounts"))
    services = listed.services
    problems = [
        f"accounts.yaml 里没有 {name}" for name in SERVICES if name not in {*services, "accounts"}
    ]
    secrets: set[str] = set()
    for name, account in services.items():
        config = _config(deployment, name)
        url = urlsplit(config.get("database_url", ""))  # 漏写了由 _check_pod 报
        if url.username:
            problems.append(f"config/{name}.yaml：database_url 里不写账号，账号由账号任务给")
        if url.path and url.path != f"/{account.database}":
            problems.append(
                f"{name} 的库：config 里是 {url.path[1:]}，账号清单是 {account.database}"
            )
        if ("redis_url" in config) != (account.redis is not None):
            problems.append(f"{name} 用不用 Redis：config/{name}.yaml 和账号清单说的不一样")
        bucket = listed.storage_bucket if account.storage is not None else None
        if config.get("oss_bucket") != bucket:
            problems.append(
                f"{name} 用的桶：config 里是 {config.get('oss_bucket')}，账号清单是 {bucket}"
            )
        #: Secret → 账号、口令挂成哪两个文件
        logins = {f"atlas-db-{name}": ("database_user", "database_password")}
        if account.redis is not None:
            logins[f"atlas-redis-{name}"] = ("redis_user", "redis_password")
        if account.storage is not None:
            logins[f"atlas-oss-{name}"] = ("oss_access_key_id", "oss_access_key_secret")
        migrate = f"atlas-db-{name}-migrate"
        secrets |= {*logins, migrate}
        for where, owner, pod in pods:
            if owner == name:
                problems += _check_logins(where, pod, name, logins, migrate)
    secrets |= {f"atlas-oss-{name}" for name in listed.storage_clients}
    grants = {n: a.storage for n, a in services.items() if a.storage is not None}
    problems += _check_storage({**grants, **listed.storage_clients})
    granted = {n for r in role.get("rules", []) for n in r.get("resourceNames", [])}
    here = "services/accounts.yaml"
    problems += [f"{here}：能写的 Secret 里少了 {n}" for n in sorted(secrets - granted)]
    problems += [f"{here}：能写的 Secret 里多了 {n}" for n in sorted(granted - secrets)]
    return problems


def _check_storage(grants: dict[str, Any]) -> list[str]:
    """租户下的目录（{uuid}/_ 开头）只归一家：别家能写的范围盖住它时，要明说只读还是不能碰。"""
    problems = []
    for owner, theirs in grants.items():
        for path in (p for p in theirs.write if p.startswith("{uuid}/_")):
            for name, mine in grants.items():
                if name == owner or not _covers(mine.write, path):
                    continue
                if not _covers((*mine.read, *mine.deny), path):
                    problems.append(
                        f"accounts.yaml：{name} 能写 {owner} 的 {path}，要放进它的 read 或 deny"
                    )
    return problems


def _covers(patterns: tuple[str, ...], path: str) -> bool:
    return any(fnmatchcase(path, pattern) for pattern in patterns)


def _check_logins(
    where: str, pod: dict[str, Any], name: str, logins: dict[str, tuple[str, str]], migrate: str
) -> list[str]:
    problems = []
    mounted = {
        (item["path"], source["secret"]["name"], item["key"])
        for source in _config_sources(pod)
        if "secret" in source
        for item in source["secret"]["items"]
    }
    migrates = [c for c in _all_containers(pod) if c.get("args") == ["migrate"]]
    only_migrates = len(migrates) == len(_all_containers(pod))  # 单独的迁移任务，不用运行账号
    if not only_migrates:
        for secret, fields in logins.items():
            for key, field in zip(("username", "password"), fields, strict=True):
                if (f"{name}.secrets/{field}", secret, key) not in mounted:
                    problems.append(f"{where}：没有从 {secret} 挂 {field}")
    volume = {v["name"] for v in pod["volumes"] if v.get("secret", {}).get("secretName") == migrate}
    for c in _all_containers(pod):
        has = any(
            m["name"] in volume and m["mountPath"] == MIGRATE_MOUNT for m in c["volumeMounts"]
        )
        if has != (c in migrates):
            problems.append(f"{where}：迁移账号 {migrate} 只能给迁移的容器挂（{c['name']}）")
    return problems


def _all_containers(pod: dict[str, Any]) -> list[dict[str, Any]]:
    return [*pod.get("initContainers", []), *pod["containers"]]


def _config_sources(pod: dict[str, Any]) -> list[dict[str, Any]]:
    volume = next((v for v in pod.get("volumes", []) if v["name"] == "config"), {})
    sources: list[dict[str, Any]] = volume.get("projected", {}).get("sources", [])
    return sources


def _check_limits(where: str, spec: dict[str, Any]) -> list[str]:
    """最小权限和用量上限：普通用户、不能提权、根目录只读、内存有上限、卡死会被重启。
    前两项漏了 K8s 会拒绝（00-namespaces.yaml），后面几项它不管，只能在这里查。"""
    problems = []
    pod = spec.get("securityContext", {})
    if not (pod.get("runAsNonRoot") and pod.get("runAsUser") and pod.get("seccompProfile")):
        problems.append(f"{where}：没有写成普通用户（securityContext）")
    if "serviceAccountName" not in spec and spec.get("automountServiceAccountToken") is not False:
        problems.append(f"{where}：用不到 K8s 接口，要写 automountServiceAccountToken: false")
    for c in [*spec.get("initContainers", []), *spec["containers"]]:
        security = c.get("securityContext", {})
        wants = {
            "不能提权": security.get("allowPrivilegeEscalation") is False,
            "根目录只读": security.get("readOnlyRootFilesystem") is True,
            "去掉全部特权": security.get("capabilities") == {"drop": ["ALL"]},
            "内存上限": "memory" in c.get("resources", {}).get("limits", {}),
            "单独的 /tmp": "/tmp" in {m["mountPath"] for m in c.get("volumeMounts", [])},
        }
        if "readinessProbe" in c:
            wants["存活探针"] = "livenessProbe" in c
        problems += [f"{where}：容器 {c['name']} 缺「{k}」" for k, ok in wants.items() if not ok]
    return problems


def _check_pod(
    where: str, doc: dict[str, Any], spec: dict[str, Any], service: Service, values: dict[str, Any]
) -> list[str]:
    problems = []
    for c in _all_containers(spec):
        if MOUNT not in {m["mountPath"] for m in c.get("volumeMounts", [])}:
            problems.append(f"{where}：容器 {c['name']} 没有挂 {MOUNT}")
        extra = sorted({e["name"] for e in c.get("env", [])} - ENV_ALLOWED)
        if extra or "envFrom" in c:
            problems.append(
                f"{where}：容器 {c['name']} 用了环境变量 {'、'.join(extra) or 'envFrom'}，"
                "配置写进 deploy/local/config/，机密挂成文件"
            )
    # 跑完就退出的任务没有指标端口
    if doc["kind"] == "Deployment" and METRICS_PORT not in {
        p["containerPort"] for c in spec["containers"] for p in c.get("ports", [])
    }:
        problems.append(f"{where}：没有写指标端口 {METRICS_PORT}")

    paths = [item["path"] for s in _config_sources(spec) for b in s.values() for item in b["items"]]
    secrets = {path for path in paths if ".secrets/" in path}
    name = service.name
    cls = settings_class(name)
    fields = deploy_fields(cls)
    params = {s.field: s.name for s in params_of(cls)}
    with tempfile.TemporaryDirectory() as tmp:
        for path in set(paths) - secrets:
            (Path(tmp) / path).write_text(values["config"][path], encoding="utf-8")
        try:
            settings = read_config(Path(tmp), name, fields, params)
        except ConfigFileError as exc:
            return [*problems, f"{where}：{exc}"]
    given = set(settings)
    for path in secrets:
        folder, field = path.split("/")
        if folder != f"{name}.secrets" or field not in fields:
            problems.append(f"{where}：机密 {path} 不对应任何设置")
        given.add(field)
    for field, info in fields.items():
        needed = info.is_required() or (local_only_default(info) and field.endswith("_url"))
        if needed and field not in given:
            problems.append(f"{where}：缺必填项 {field}")
        if is_secret(field, info) and field in settings:
            problems.append(f"{where}：{field} 是机密，不能写在配置文件里")
    try:
        checked = cls.model_validate(_by_alias(cls, settings))
    except ValueError as exc:
        return [*problems, f"{where}：{exc}"]
    if not params:  # 一次性的命令，没有系统参数
        return problems
    return problems + _check_params(name, checked, json.loads(values["params"] or "{}"))


def _check_params(name: str, settings: AppSettings, seeds: dict[str, Any]) -> list[str]:
    """系统参数的初始值：和部署时写进库的那条命令用同一份登记、同一套校验。"""
    service = importlib.import_module(f"atlas_{name}.__main__").service
    keys = {key.name: key for key in service.keys(settings)}
    # 默认值给本机开发用；写成集群里的域名，单独起一个服务时连不上，换个命名空间又会漏配
    problems = [
        f"{name} 的系统参数 {key.name}：默认值是集群里的地址，写到 deploy/local/params/{name}.json"
        for key in keys.values()
        if ".svc.cluster.local" in str(key.default)
    ]
    for key, value in seeds.items():
        if key not in keys:
            problems.append(f"deploy/local/params/{name}.json：没有 {key} 这个系统参数")
            continue
        try:
            keys[key].check_value(value)
        except TypeMismatch as exc:
            problems.append(f"deploy/local/params/{name}.json 的 {key}：{exc}")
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
