# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml==6.0.3"]
# ///
"""部署命令：算出每个服务该用哪个镜像、哪份配置，只更新变了的；没起来就自动退回上一版。

    uv run --script scripts/release.py plan [服务…]        要更新哪些、为什么，镜像齐不齐；不动集群
    uv run --script scripts/release.py apply [服务…]       更新变了的；不写服务 = 全部
    uv run --script scripts/release.py rollback report    退回上一版
    uv run --script scripts/release.py in-use             最近两版用到的镜像（清旧镜像时留着它们）

平时不直接跑它：地址从 deploy/local/apply.sh、deploy/server/deploy.sh 传进来。

★ 一个服务一个 Helm release：模板是 deploy/charts/，每个服务不同的几行在 deploy/services/。
  页面例外：全部站点是一个 release（pages），在一个 Pod 里，一个站点一个容器。
★ 该用哪个镜像由 scripts/images.py 算，和构建流水线是同一份算法：不用记标签，main 是什么就部署什么。
★ --images registry（服务器）：镜像要在仓库里、签名要是我们的流水线签的，按摘要部署。
  --images docker（本机）：用本机构建好的（scripts/images.py build）。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from images import Image, Images, Registry, tool  # noqa: E402

NAMESPACE = "atlas-system"
#: 谁在流水线上签的名：仓库里的这个流程、在 main 上跑
SIGNER = "https://github.com/work-zhg/atlas/.github/workflows/images.yml@refs/heads/main"
ISSUER = "https://token.actions.githubusercontent.com"
#: 同时更新几个：小机器上一起起会互相拖慢
AT_ONCE = 4
#: 一个服务最多等多久。先停旧的再起新的那个（agent）的迁移单独跑，老库可能要很久
WAIT, WAIT_FOR_JOB = "10m", "30m"
#: 新的副本反复起不来几次就不等了，马上退回（K8s 重启它的间隔会翻倍，第 3 次大约在一分钟后）
CRASHES = 3


@dataclass(frozen=True)
class Stage:
    """一批一起更新的。做完这一批（连同后面的命令）才开始下一批。"""

    names: tuple[str, ...]
    #: 做完接着跑的命令；可以重复跑
    then: tuple[str, ...] = ()
    stdin: str = ""


#: 先后顺序：账号 → 用户中心（都依赖它）→ KMS（存密钥、转发模型都要它）→ 其余 → 页面。
#: 没列出来的归「其余」
FIRST = (
    # 每个服务的库、账号、口令都由它建好，后面的 Pod 才有得挂
    Stage(("accounts",), ("deploy/local/accounts.sh", "apply")),
    Stage(("usercenter",)),
    # 各应用的密钥和调用方（c4-model/kms/design-kms.html 接入 2）：只加不减。
    # ★ 这样建的密钥不在用户中心登记，只能靠「全部密钥」的级别管；新增的密钥加进 kms-keys.json
    Stage(
        ("kms",),
        (
            *("kubectl", "-n", NAMESPACE, "exec", "-i", "deploy/atlas-kms", "-c", "kms", "--"),
            *("python", "-m", "atlas_kms", "bootstrap", "-"),
        ),
        "deploy/local/kms-keys.json",
    ),
)


@dataclass(frozen=True)
class Service:
    """deploy/services/ 里的一个文件，一个 Helm release。"""

    name: str
    spec: dict[str, Any]

    @property
    def release(self) -> str:
        return f"atlas-{self.name}"

    @property
    def is_pages(self) -> bool:
        """全部页面那一个：一个 Pod，每个站点一个容器、一个镜像。"""
        return "sites" in self.spec

    @property
    def chart(self) -> str:
        return "deploy/charts/pages" if self.is_pages else "deploy/charts/service"

    @property
    def wait(self) -> str:
        return WAIT_FOR_JOB if self.spec.get("migrate") == "job" else WAIT


@dataclass
class Change:
    service: Service
    values: dict[str, Any]
    #: 为什么要更新；空 = 不用动
    reasons: list[str]
    #: 现在这一版的状态；没装过是 None
    status: str | None


class Deployment:
    """从仓库里的文件算出每个 release 该是什么样。不碰集群。"""

    def __init__(
        self,
        replacements: dict[str, str],
        *,
        without: frozenset[str] = frozenset(),
        root: Path = ROOT,
        manifests: Path | None = None,
    ) -> None:
        self.root = root
        self.replacements = replacements
        #: 没装的服务，连同它的运营页面
        self.without = without | {f"{name}-ops-web" for name in without}
        #: 部署配置所在的目录（测试换成改过的一份）
        self.manifests = manifests or root / "deploy"
        self.images = Images(root)

    @cached_property
    def services(self) -> dict[str, Service]:
        found = {}
        for path in sorted((self.manifests / "services").glob("*.yaml")):
            spec = yaml.safe_load(path.read_text(encoding="utf-8"))
            if path.stem != spec["service"]:
                raise SystemExit(f"{path.name}：service 要和文件名一样")
            if "sites" in spec:
                spec["sites"] = {n: s for n, s in spec["sites"].items() if n not in self.without}
            if path.stem not in self.without:
                found[path.stem] = Service(path.stem, spec)
        return found

    def stages(self) -> list[Stage]:
        """按先后排好的全部服务。"""
        placed = {n for s in FIRST for n in s.names}
        rest = [s for s in self.services.values() if s.name not in placed]
        later = (
            Stage(tuple(s.name for s in rest if not s.is_pages)),
            Stage(tuple(s.name for s in rest if s.is_pages)),
        )
        return [*FIRST, *later]

    def wanted(self, service: Service) -> list[Image]:
        """它要用的镜像：一般一个，页面是每个站点一个。"""
        names = service.spec["sites"] if service.is_pages else [service.name]
        return [self.images.all[n] for n in names]

    def values(self, service: Service, digests: dict[str, str] | None = None) -> dict[str, Any]:
        """digests：镜像的名字 → 摘要；没给的留空（本机构建的没有摘要）。"""
        images = {
            i.name: {
                "repository": f"{self.images.registry}/{i.repository}",
                "tag": i.tag,
                "digest": (digests or {}).get(i.name, ""),
            }
            for i in self.wanted(service)
        }
        if service.is_pages:
            sites = {n: {**s, "image": images[n]} for n, s in service.spec["sites"].items()}
            return {**service.spec, "sites": sites}
        return {
            **service.spec,
            "image": images[service.name],
            "config": self._config(service),
            "params": self._params(service),
        }

    def _config(self, service: Service) -> dict[str, str]:
        wanted = [f"{service.name}.yaml"]
        wanted += [w["overlay"] for w in service.spec["workloads"].values() if "overlay" in w]
        folder = self.manifests / "local/config"
        return {name: self.fill((folder / name).read_text(encoding="utf-8")) for name in wanted}

    def _params(self, service: Service) -> str:
        """系统参数的初始值。指向没装的服务的那些不写：留空 = 没有部署。"""
        path = self.manifests / f"local/params/{service.name}.json"
        if not path.is_file():
            return ""
        params = json.loads(self.fill(path.read_text(encoding="utf-8")))
        absent = [f"//atlas-{n}." for n in self.without]
        kept = {k: v for k, v in params.items() if not any(a in str(v) for a in absent)}
        return json.dumps(kept, ensure_ascii=False, indent=2)

    def fill(self, text: str) -> str:
        """把占位换成这个环境的真实地址。先换长的：__HOST_IP__:5433 要在 __HOST_IP__ 前面。"""
        for mark in sorted(self.replacements, key=len, reverse=True):
            text = text.replace(mark, self.replacements[mark])
        if left := re.search(r"__[A-Z][A-Z_]*__", text):
            raise SystemExit(f"占位 {left[0]} 没有给值")
        return text

    def render(self, service: Service, values: dict[str, Any]) -> list[dict[str, Any]]:
        """这个 release 的全部 K8s 对象。"""
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as file:
            json.dump(values, file, ensure_ascii=False)
            file.flush()
            return _objects(
                helm("template", service.release, str(self.manifests / service.chart[7:]), file)
            )


def _images(values: dict[str, Any], name: str) -> dict[str, dict[str, str]]:
    """一个 release 的 values 里写了哪些镜像：名字 → {repository, tag, digest}。"""
    if "sites" in values:
        return {n: s["image"] for n, s in values["sites"].items()}
    return {name: values["image"]} if "image" in values else {}


# ── Helm ──


class Helm:
    @cached_property
    def path(self) -> str:
        return tool("helm")

    def __call__(self, *args: Any, give_up: Callable[[], bool] | None = None) -> str:
        """give_up：每隔几秒问一次，说不等了就停下（算这次更新失败）。"""
        command = [self.path, "--namespace", NAMESPACE]
        for arg in args:
            command += [arg] if isinstance(arg, str) else ["--values", arg.name]
        pipe, gave_up = subprocess.PIPE, False
        with subprocess.Popen(command, stdout=pipe, stderr=pipe, text=True, cwd=ROOT) as running:
            while True:
                try:
                    out, err = running.communicate(timeout=5 if give_up else None)
                    break
                except subprocess.TimeoutExpired:
                    if give_up and not gave_up and give_up():
                        running.terminate()  # Helm 会把这一版记成失败再退出
                        gave_up = True
        if running.returncode and gave_up:
            raise HelmError("新的副本反复起不来，不再等了")
        if running.returncode:
            said = err.strip() or out.strip()
            raise HelmError(said or f"Helm 被打断了（{running.returncode}）")
        return out


class HelmError(RuntimeError):
    pass


helm = Helm()

#: kubectl apply 在对象上留的记录：上一次 apply 的整份清单
APPLIED = "kubectl.kubernetes.io/last-applied-configuration"


def kubectl(*args: str, text: str | None = None) -> str:
    """text：从标准输入给它的。"""
    done = subprocess.run(
        ["kubectl", "--namespace", NAMESPACE, *args], input=text, capture_output=True, text=True
    )
    if done.returncode:
        raise HelmError(done.stderr.strip() or f"kubectl {args[0]} 没成（{done.returncode}）")
    return done.stdout


def _objects(text: str) -> list[dict[str, Any]]:
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    return [d for d in yaml.load_all(text, loader) if d]


def _keyed(objects: list[dict[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    return {
        (o["kind"], o["metadata"].get("namespace", NAMESPACE), o["metadata"]["name"]): o
        for o in objects
    }


# ── 比 ──


@dataclass
class Cluster:
    """集群里现在是什么样，怎么更新它。"""

    deployment: Deployment
    #: 镜像从哪来：registry 或 docker
    source: str
    _registry: Registry = field(init=False)

    def __post_init__(self) -> None:
        self._registry = Registry(self.deployment.images.registry)

    @cached_property
    def installed(self) -> dict[str, dict[str, Any]]:
        found = json.loads(helm("list", "--all", "--max", "1000", "--output", "json"))
        return {r["name"]: r for r in found}

    @cached_property
    def leftovers(self) -> set[str]:
        """哪些 Deployment 可能还带着以前 kubectl apply 的字段（见 _tidy）。"""
        found = json.loads(kubectl("get", "deployments", "--output", "json"))["items"]
        return {
            d["metadata"]["name"] for d in found if APPLIED in d["metadata"].get("annotations", {})
        }

    @property
    def releases(self) -> list[str]:
        return [s.release for s in self.deployment.services.values()]

    def plan(self, names: list[str]) -> list[Change]:
        services = [self.deployment.services[n] for n in names]
        self.deployment.images.all  # noqa: B018  先算好标签：下面几个线程一起用
        self.installed, self.leftovers  # noqa: B018
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(self._compare, services))

    def _compare(self, service: Service) -> Change:
        installed = self.installed.get(service.release)
        wanted = self.deployment.wanted(service)
        if installed is None:
            values = self.deployment.values(service, {i.name: self._digest(i) for i in wanted})
            return Change(service, values, ["还没装过"], None)
        old = json.loads(helm("get", "values", service.release, "--output", "json")) or {}
        had = _images(old, service.name)
        digests, reasons = {}, []
        for image in wanted:
            before = had.get(image.name, {})
            if before.get("tag") == image.tag:
                digests[image.name] = before.get("digest", "")
                continue
            digests[image.name] = self._digest(image)
            which = f"{image.name} " if service.is_pages else ""
            reasons.append(f"{which}镜像 {before.get('tag', '？')} → {image.tag}")
        values = self.deployment.values(service, digests)
        if old.get("config") != values.get("config"):
            reasons.append("配置变了")
        if old.get("params") != values.get("params"):
            reasons.append("系统参数的初始值变了")
        if installed["status"] != "deployed":
            reasons.append(f"上一次没做完（{installed['status']}）")
        if self._untidy(service):
            reasons.append("还带着以前 kubectl apply 的字段")
        if not reasons:
            now = helm("get", "manifest", service.release) + helm("get", "hooks", service.release)
            if _keyed(_objects(now)) != _keyed(self.deployment.render(service, values)):
                reasons.append("部署写法变了")
        return Change(service, values, reasons, installed["status"])

    def _digest(self, image: Image) -> str:
        """该用的镜像在不在。registry：返回它的摘要，没有就是空；docker：本机的没有摘要。"""
        if self.source == "registry":
            return self._registry.digest(image) or "missing"
        reference = self.deployment.images.reference(image)
        found = subprocess.run(["docker", "image", "inspect", reference], capture_output=True)
        return "" if found.returncode == 0 else "missing"

    def verify(self, changes: list[Change]) -> None:
        """要用的镜像都在、签名都对。有一个不对就全停下，什么都还没动。"""
        images = [i for c in changes for i in _images(c.values, c.service.name).values()]
        missing = [f"{i['repository']}:{i['tag']}" for i in images if i["digest"] == "missing"]
        if missing:
            where = "镜像仓库" if self.source == "registry" else "本机"
            hint = (
                "在 GitHub 的 Actions 页面对 main 手动跑一次 CI，跑完才有；"
                "工作区有没提交的改动时标签也对不上（git status）"
                if self.source == "registry"
                else "先跑 uv run --script scripts/images.py build"
            )
            raise SystemExit(f"{where}里没有这些镜像：\n  {'\n  '.join(missing)}\n{hint}")
        if self.source == "registry":
            cosign = tool("cosign")
            with ThreadPoolExecutor(AT_ONCE) as pool:
                bad = [b for b in pool.map(lambda i: _bad_signature(cosign, i), images) if b]
            if bad:
                raise SystemExit("签名不对，不部署：\n  " + "\n  ".join(bad))

    # ------------------------------------------------------------------ 更新

    def update(self, change: Change) -> str | None:
        """更新一个服务。成功返回 None；失败时已经退回上一版，返回原因。"""
        service = change.service
        if change.status is not None and change.status.startswith("pending"):
            self._unstick(service)
        before = {p["metadata"]["uid"] for p in _pods(service)}

        def crashing() -> bool:
            """新的副本反复起不来。以前就在的不算：它们可能正是这次要修的。"""
            return any(
                c.get("restartCount", 0) >= CRASHES
                for p in _pods(service)
                if p["metadata"]["uid"] not in before
                for c in _containers(p)
            )

        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as file:
            json.dump(change.values, file, ensure_ascii=False)
            file.flush()
            try:
                if change.status is not None:
                    self._tidy(service)
                helm(
                    "upgrade",
                    service.release,
                    str(self.deployment.manifests / service.chart[7:]),
                    file,
                    "--install",
                    # 以前是 kubectl apply 出来的：接过来管，不删了重建
                    "--take-ownership",
                    "--wait",
                    "--timeout",
                    service.wait,
                    "--history-max",
                    "5",
                    give_up=crashing,
                )
                if change.status is None:
                    self._tidy(service)
                return None
            except HelmError as exc:
                why = [str(exc), *_not_ready(service)]
        # ★ 不用 Helm 自带的 --atomic：它马上就退回，来不及看是哪个容器、为什么没起来；
        #   第一次装失败时它会把接过来的旧服务也一起删掉
        good = _last_good(service)
        if good is None:
            return "\n".join([*why, "第一次用模板装，没有上一版可退：旧的副本还在，看上面的原因"])
        helm("rollback", service.release, str(good), "--wait", "--timeout", service.wait)
        return "\n".join([*why, f"已经退回上一版（第 {good} 次）"])

    def _untidy(self, service: Service) -> list[str]:
        """这个服务里要清的 Deployment。"""
        names = service.spec.get("workloads", {service.name: None})
        return [name for n in names if (name := f"atlas-{n}") in self.leftovers]

    def _tidy(self, service: Service) -> None:
        """清掉接管以前留下的字段：线上只留 Helm 清单里写的。

        ★ Helm 只比自己前后两版清单，接管以前就在的字段（多半是环境变量）它看不见，会一直留着。环境
          变量比配置文件优先；引用的旧 Secret 一删，机器重启后 Pod 就再也起不来。
          kubectl apply 会对照自己上次的记录，把清单里没有的删掉；清完去掉记录，以后只由 Helm 管。
        """
        names = self._untidy(service)
        if not names:
            return
        wanted = [
            o
            for o in _objects(helm("get", "manifest", service.release))
            if o["kind"] == "Deployment" and o["metadata"]["name"] in names
        ]
        kubectl("apply", "--filename", "-", text=yaml.safe_dump_all(wanted, allow_unicode=True))
        for name in names:
            kubectl("rollout", "status", f"deployment/{name}", "--timeout", service.wait)
        kubectl("annotate", *(f"deployment/{n}" for n in names), f"{APPLIED}-")

    def retire_single_pages(self) -> None:
        """以前一个站点一个 release：合到一个 Pod 以后，新的起来了才删旧的。"""
        for service in self.deployment.services.values():
            for site in service.spec.get("sites", {}):
                if f"atlas-{site}" in self.installed:
                    helm("uninstall", f"atlas-{site}", "--wait")
                    print(f"✓ {site} 单独的那个 Pod 已删，页面在 {service.release} 里", flush=True)

    def _unstick(self, service: Service) -> None:
        """上一次做到一半被打断（按了 Ctrl-C、断网）：Helm 会一直认为还有人在更新，不让动。"""
        good = _last_good(service)
        if good is not None:
            helm("rollback", service.release, str(good), "--wait", "--timeout", service.wait)
            return
        # 第一次装就被打断：只删 Helm 自己的记录，已经建好的对象留着，接着装
        subprocess.run(
            [
                *("kubectl", "-n", NAMESPACE, "delete", "secret"),
                *("--selector", f"owner=helm,name={service.release}"),
            ],
            check=True,
        )


def _bad_signature(cosign: str, image: dict[str, str]) -> str | None:
    reference = f"{image['repository']}@{image['digest']}"
    command = [cosign, "verify", reference, "--certificate-identity", SIGNER]
    done = subprocess.run(
        [*command, "--certificate-oidc-issuer", ISSUER], capture_output=True, text=True
    )
    return f"{reference}：{done.stderr.strip()[-300:]}" if done.returncode else None


def _last_good(service: Service) -> int | None:
    history = json.loads(helm("history", service.release, "--output", "json"))
    good = [int(r["revision"]) for r in history if r["status"] in ("deployed", "superseded")]
    return max(good, default=None)


#: 正常启动过程里也会有的等待
STARTING = ("PodInitializing", "ContainerCreating")


def _pods(service: Service) -> list[dict[str, Any]]:
    names = [f"atlas-{n}" for n in service.spec.get("workloads", {service.name: None})]
    if service.spec.get("migrate") == "job":
        names.append(f"atlas-{service.name}-migrate")
    selector = f"app in ({','.join(names)})"
    done = subprocess.run(
        ["kubectl", "-n", NAMESPACE, "get", "pods", "--selector", selector, "--output", "json"],
        capture_output=True,
        text=True,
    )
    pods: list[dict[str, Any]] = json.loads(done.stdout)["items"] if done.returncode == 0 else []
    return pods


def _containers(pod: dict[str, Any]) -> list[dict[str, Any]]:
    status = pod["status"]
    return [*status.get("initContainerStatuses", []), *status.get("containerStatuses", [])]


def _not_ready(service: Service) -> list[str]:
    """没起来的是哪个容器、它说了什么。"""
    out = []
    for pod in _pods(service):
        name = pod["metadata"]["name"]
        for condition in pod["status"].get("conditions", []):
            if condition["type"] == "PodScheduled" and condition["status"] == "False":
                out.append(f"{name} 排不上：{condition.get('message', '')}")
        for container in _containers(pod):
            now = container["state"]
            waiting = now.get("waiting", {})
            ended = now.get("terminated") or container.get("lastState", {}).get("terminated", {})
            waits = waiting.get("reason", "")
            if ended.get("exitCode", 0) == 0 and waits in ("", *STARTING):
                continue
            reason = waits or ended.get("reason", "")
            said = (ended.get("message") or waiting.get("message") or "").strip()
            out.append(f"{name} 的 {container['name']}（{reason}）：{said[-1500:]}")
    return out


# ── 命令 ──


def _show(changes: list[Change]) -> None:
    moving = [c for c in changes if c.reasons]
    for change in moving:
        print(f"  {change.service.name:<16}{'；'.join(change.reasons)}")
    print(f"要更新 {len(moving)} 个，其余 {len(changes) - len(moving)} 个不动", flush=True)


def apply(cluster: Cluster, names: list[str]) -> int:
    changes = {c.service.name: c for c in cluster.plan(names)}
    _show(list(changes.values()))
    cluster.verify([c for c in changes.values() if c.reasons])
    done: list[str] = []
    for stage in cluster.deployment.stages():
        moving = [changes[n] for n in stage.names if n in changes and changes[n].reasons]
        with ThreadPoolExecutor(AT_ONCE) as pool:
            results = list(pool.map(cluster.update, moving))
        failed = False
        for change, problem in zip(moving, results, strict=True):
            if problem is None:
                tags = {i["tag"] for i in _images(change.values, change.service.name).values()}
                now = tags.pop() if len(tags) == 1 else f"{len(tags)} 个镜像"
                print(f"✓ {change.service.name} 已更新到 {now}", flush=True)
                done.append(change.service.name)
            else:
                failed = True
                print(f"✗ {change.service.name} 没起来：\n{problem}", file=sys.stderr, flush=True)
        if failed:
            print("停在这里，后面的没有动", file=sys.stderr)
            return 1
        if stage.then and any(n in changes for n in stage.names):
            stdin = (ROOT / stage.stdin).read_text(encoding="utf-8") if stage.stdin else None
            subprocess.run(stage.then, cwd=ROOT, input=stdin, text=True, check=True)
    if any(c.service.is_pages for c in changes.values()):
        cluster.retire_single_pages()
    print(f"更新了 {len(done)} 个，其余 {len(changes) - len(done)} 个没动")
    return 0


def in_use(cluster: Cluster) -> list[str]:
    """每个服务最近两版用到的镜像。"""

    def images(release: str) -> set[str]:
        found = set()
        for revision in json.loads(helm("history", release, "--output", "json"))[-2:]:
            number = str(revision["revision"])
            values = json.loads(helm("get", "values", release, "--revision", number, "-o", "json"))
            for image in _images(values, release).values():
                # 按摘要部署的，节点上存的名字也是按摘要的
                at = f"@{image['digest']}" if image.get("digest") else f":{image['tag']}"
                found.add(f"{image['repository']}{at}")
        return found

    installed = [r for r in cluster.releases if r in cluster.installed]
    with ThreadPoolExecutor(8) as pool:
        return sorted(set().union(*pool.map(images, installed)))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("command", choices=["plan", "apply", "rollback", "in-use"])
    parser.add_argument("names", nargs="*", help="服务；页面写 pages；不写 = 全部")
    parser.add_argument("--images", choices=["registry", "docker"], default="docker")
    parser.add_argument("--without", action="append", default=[], help="这个环境没装的服务")
    parser.add_argument("--replace", action="append", default=[], metavar="占位=值")
    args = parser.parse_args(argv)

    replacements = dict(item.split("=", 1) for item in args.replace)
    deployment = Deployment(replacements, without=frozenset(args.without))
    unknown = [n for n in args.names if n not in deployment.services]
    if unknown:
        raise SystemExit(f"没有 {'、'.join(unknown)}；有：{' '.join(deployment.services)}")
    cluster = Cluster(deployment, args.images)
    names = args.names or list(deployment.services)
    if args.command == "plan":
        changes = cluster.plan(names)
        _show(changes)
        cluster.verify([c for c in changes if c.reasons])
        return 0
    if args.command == "apply":
        return apply(cluster, names)
    if args.command == "in-use":
        print("\n".join(in_use(cluster)))
        return 0
    if not args.names:
        raise SystemExit("退回哪个？写上名字")
    for name in args.names:  # 一个一个退：退回是出了事才做的，看清楚每一个的结果
        helm("rollback", f"atlas-{name}", "--wait", "--timeout", deployment.services[name].wait)
        print(f"✓ {name} 已退回上一版")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
