"""部署命令：模板渲染出来的对不对；只更新变了的；没起来的退回上一版。

真集群里的整个过程在 k3s 里演练过；这里用假的 Helm 看它怎么决定。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import release  # noqa: E402
from release import Change, Cluster, Deployment, HelmError, Service  # noqa: E402

SAMPLES = {
    "__HOST_IP__": "10.0.0.9",
    "__HOST_IP__:5433": "postgres:5432",
    "__PUBLIC_ORIGIN__": "https://example",
    "__PUBLIC_HTTPS__": "true",
    "__PLATFORM_NETWORKS__": '["10.0.0.0/8"]',
}


@pytest.fixture(scope="module")
def deployment() -> Deployment:
    return Deployment(SAMPLES)


@pytest.fixture(scope="module")
def objects(deployment: Deployment) -> dict[str, list[dict[str, Any]]]:
    """服务 → 它的全部 K8s 对象。"""
    return {
        name: deployment.render(service, deployment.values(service))
        for name, service in deployment.services.items()
    }


# ── 渲染出来的 ──


def test_only_the_management_paths_of_kms_are_let_in(
    objects: dict[str, list[dict[str, Any]]],
) -> None:
    """加密、解密的接口不在内部入口上：谁都不能经网关让 KMS 解密。"""
    [ingress] = [o for o in objects["kms"] if o["kind"] == "Ingress"]
    [rule] = ingress["spec"]["rules"]
    assert [(p["pathType"], p["path"]) for p in rule["http"]["paths"]] == [
        *[("Prefix", p) for p in ("/v1/keys", "/v1/audit", "/v1/root", "/v1/configs")],
        ("Exact", "/v1/me"),
    ]


def test_one_version_is_put_everywhere(objects: dict[str, list[dict[str, Any]]]) -> None:
    """一个服务的迁移、初始值、主进程用的是同一个镜像。"""
    for name, made in objects.items():
        text = json.dumps(made)
        images = {part.split('"')[0] for part in text.split('"image": "')[1:]}
        assert len(images) == 1, name


def test_a_service_that_is_not_installed_is_left_out_everywhere() -> None:
    small = Deployment(SAMPLES, without=frozenset({"dataplatform"}))
    assert "dataplatform" not in small.services
    everything = Deployment(SAMPLES)
    hosts = {d: set(d.values(d.services["pages"])["hosts"]) for d in (small, everything)}
    assert hosts[everything] - hosts[small] == {"dataplatform-ops-ui"}
    params = {
        d: json.loads(d.values(d.services["opscenter"])["params"]) for d in (small, everything)
    }
    assert "http://atlas-dataplatform." in json.dumps(params[everything])
    assert "atlas-dataplatform" not in json.dumps(params[small])


def test_an_address_nobody_gave_stops_everything() -> None:
    with pytest.raises(SystemExit, match="__PUBLIC_ORIGIN__"):
        Deployment({"__HOST_IP__": "x"}).fill("a: __HOST_IP__\nb: __PUBLIC_ORIGIN__")


# ── 怎么更新 ──


class FakeHelm:
    """记着装了什么、收到过什么命令。渲染模板仍用真的。"""

    def __init__(self, real: Any) -> None:
        self.real = real
        self.installed: dict[str, dict[str, Any]] = {}
        self.history: dict[str, list[str]] = {}
        self.manifest = ""
        self.breaks = False
        self.calls: list[str] = []
        #: 还带着 kubectl apply 记录的 Deployment
        self.applied: list[str] = []

    def __call__(self, *args: Any, give_up: Any = None) -> str:
        if args[0] == "template":
            return str(self.real(*args))
        words = [a for a in args if isinstance(a, str)]
        self.calls.append(" ".join(words[:3]))
        match words[0], words[1] if len(words) > 1 else "":
            case "list", _:
                return json.dumps(
                    [{"name": n, "status": h[-1]} for n, h in self.history.items() if h]
                )
            case "get", "values":
                return json.dumps(self.installed[words[2]])
            case "get", "manifest":
                return self.manifest
            case "history", name:
                rows = enumerate(self.history[name], 1)
                return json.dumps([{"revision": n, "status": s} for n, s in rows])
            case "upgrade", name:
                self.history.setdefault(name, []).append("failed" if self.breaks else "deployed")
                if self.breaks:
                    raise HelmError("新的副本反复起不来，不再等了")
        return ""

    def kubectl(self, *args: str, text: str | None = None) -> str:
        if args[0] == "get":
            marked = {"annotations": {release.APPLIED: "{}"}}
            return json.dumps(
                {"items": [{"metadata": {"name": n, **marked}} for n in self.applied]}
            )
        self.calls.append(" ".join(["kubectl", *args[:2]]))
        if args[0] == "apply":
            self.given = list(yaml.safe_load_all(text or ""))
        return ""


@pytest.fixture
def helm(monkeypatch: pytest.MonkeyPatch) -> FakeHelm:
    fake = FakeHelm(release.helm)
    monkeypatch.setattr(release, "helm", fake)
    monkeypatch.setattr(release, "_pods", lambda service: [])
    monkeypatch.setattr(release, "kubectl", fake.kubectl)
    return fake


@pytest.fixture
def report(deployment: Deployment) -> Service:
    return deployment.services["report"]


def _cluster(deployment: Deployment, monkeypatch: pytest.MonkeyPatch) -> Cluster:
    monkeypatch.setattr(Cluster, "_digest", lambda self, image: "")
    return Cluster(deployment, "docker")


def _install(helm: FakeHelm, deployment: Deployment, service: Service, **changes: Any) -> None:
    values = deployment.values(service)
    helm.installed[service.release] = values | changes
    helm.history[service.release] = ["deployed"]
    helm.manifest = yaml.safe_dump_all(deployment.render(service, values))


def _reasons(cluster: Cluster) -> list[str]:
    [change] = cluster.plan(["report"])
    return change.reasons


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({}, []),
        ({"config": {"report.yaml": "old"}}, ["配置变了"]),
        ({"params": "{}"}, ["系统参数的初始值变了"]),
        ({"image": {"tag": "0" * 16}}, ["镜像"]),
    ],
)
def test_it_says_why_a_service_moves(
    helm: FakeHelm,
    deployment: Deployment,
    report: Service,
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, Any],
    why: list[str],
) -> None:
    _install(helm, deployment, report, **changes)
    reasons = _reasons(_cluster(deployment, monkeypatch))
    assert len(reasons) == len(why)
    assert all(r.startswith(w) for r, w in zip(reasons, why, strict=True))


def test_changing_only_the_template_moves_it_too(
    helm: FakeHelm, deployment: Deployment, report: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(helm, deployment, report)
    assert "memory: 384Mi" in helm.manifest
    helm.manifest = helm.manifest.replace("memory: 384Mi", "memory: 256Mi")
    assert _reasons(_cluster(deployment, monkeypatch)) == ["部署写法变了"]


@pytest.mark.parametrize(
    ("before", "ends"),
    [
        # 有上一版就退回去
        (["superseded", "deployed"], "rollback atlas-report 2"),
        # 上一次已经是坏的：退到最近一次好的，不是退到坏的那次
        (["deployed", "failed"], "rollback atlas-report 1"),
        # 第一次用模板装：旧的副本还在跑，什么都不删
        ([], "history atlas-report --output"),
    ],
)
def test_a_service_that_does_not_come_up_goes_back(
    helm: FakeHelm,
    deployment: Deployment,
    report: Service,
    monkeypatch: pytest.MonkeyPatch,
    before: list[str],
    ends: str,
) -> None:
    helm.history[report.release] = list(before)
    helm.breaks = True
    change = Change(report, deployment.values(report), ["镜像"], before[-1] if before else None)
    problem = _cluster(deployment, monkeypatch).update(change)
    assert problem is not None and "反复起不来" in problem
    assert helm.calls[-1] == ends
    assert not any(c.startswith("uninstall") for c in helm.calls)


def test_an_update_that_was_cut_off_is_cleared_first(
    helm: FakeHelm, deployment: Deployment, report: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """上一次做到一半断了：先退到好的那版，再更新；不然 Helm 一直说「还有人在更新」。"""
    helm.history[report.release] = ["deployed", "pending-upgrade"]
    change = Change(report, deployment.values(report), ["上一次没做完"], "pending-upgrade")
    assert _cluster(deployment, monkeypatch).update(change) is None
    moves = [c for c in helm.calls if c.startswith(("rollback", "upgrade"))]
    assert [m.split()[0] for m in moves] == ["rollback", "upgrade"]


@pytest.mark.parametrize(
    ("status", "order"),
    [
        # 早就接管了：先清再更新，不然新副本照样引用已经删掉的 Secret
        ("deployed", ["kubectl", "kubectl", "kubectl", "upgrade"]),
        # 这次才接管：接过来了才有清单可对照
        (None, ["upgrade", "kubectl", "kubectl", "kubectl"]),
    ],
)
def test_fields_left_by_kubectl_apply_are_cleared(
    helm: FakeHelm,
    deployment: Deployment,
    report: Service,
    monkeypatch: pytest.MonkeyPatch,
    status: str | None,
    order: list[str],
) -> None:
    """以前是 kubectl apply 出来的，Helm 接管以后旧的环境变量还在：没有别的变化也要更新一次。"""
    _install(helm, deployment, report)
    helm.applied = ["atlas-report", "atlas-kms"]
    assert _reasons(_cluster(deployment, monkeypatch)) == ["还带着以前 kubectl apply 的字段"]
    change = Change(report, deployment.values(report), ["…"], status)
    assert _cluster(deployment, monkeypatch).update(change) is None
    moves = [c for c in helm.calls if c.startswith(("kubectl", "upgrade"))]
    assert [m.split()[0] for m in moves] == order
    # 只动这个服务的 Deployment，按 Helm 的清单来
    assert [(o["kind"], o["metadata"]["name"]) for o in helm.given] == [
        ("Deployment", "atlas-report")
    ]


def test_nothing_moves_when_an_image_is_missing(
    helm: FakeHelm, deployment: Deployment, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Cluster, "_digest", lambda self, image: "missing")
    cluster = Cluster(deployment, "docker")
    with pytest.raises(SystemExit, match="没有这些镜像"):
        release.apply(cluster, ["report", "kms"])
    assert not any(c.startswith("upgrade") for c in helm.calls)


def test_all_pages_come_from_one_container(objects: dict[str, list[dict[str, Any]]]) -> None:
    made = {o["kind"]: o for o in objects["pages"]}
    assert sorted(made) == ["Deployment", "Ingress", "Service"] and len(objects["pages"]) == 3
    [container] = made["Deployment"]["spec"]["template"]["spec"]["containers"]
    [port] = container["ports"]
    # 服务器听的端口写在 nginx.conf 里，三处要对得上
    assert f"listen {port['containerPort']};" in (ROOT / "docker/pages/nginx.conf").read_text()
    [service_port] = made["Service"]["spec"]["ports"]
    assert service_port["targetPort"] == port["name"]
    # 网关按 <名>-ui 找过来，每个站点的域名都要有
    routes = yaml.safe_load((ROOT / "infra-platform/gateway/routes.yaml").read_text("utf-8"))
    wanted = {f"{s['name']}.internal.techstz.com" for s in routes["services"] if s["kind"] == "ui"}
    rules = made["Ingress"]["spec"]["rules"]
    assert {r["host"] for r in rules} == wanted
    to = [r["http"]["paths"][0]["backend"]["service"]["port"]["number"] for r in rules]
    assert set(to) == {service_port["port"]}


def test_the_images_of_an_old_version_are_kept_too(
    helm: FakeHelm, deployment: Deployment, monkeypatch: pytest.MonkeyPatch
) -> None:
    """页面以前一个站点一个镜像：清旧镜像时要认得，否则退不回那一版。"""
    pages = deployment.services["pages"]
    _install(helm, deployment, pages)
    images = [{"repository": f"x/atlas-{n}", "tag": n, "digest": ""} for n in ("web", "kms-web")]
    old = {"service": "pages", "sites": {i["tag"]: {"port": 1, "image": i} for i in images}}
    helm.installed[pages.release] = old
    cluster = _cluster(deployment, monkeypatch)
    assert release.in_use(cluster) == ["x/atlas-kms-web:kms-web", "x/atlas-web:web"]
    [change] = cluster.plan(["pages"])
    assert change.reasons[0].startswith("镜像 ？ → ")


@pytest.mark.parametrize("breaks", [False, True])
def test_the_old_pods_go_only_after_the_new_one_is_up(
    helm: FakeHelm, deployment: Deployment, monkeypatch: pytest.MonkeyPatch, breaks: bool
) -> None:
    """以前一个站点一个 release：合起来的那个没起来，旧的一个都不能动。"""
    helm.history["atlas-report-web"] = ["deployed"]
    helm.breaks = breaks
    monkeypatch.setattr(Cluster, "verify", lambda self, changes: None)
    assert release.apply(_cluster(deployment, monkeypatch), ["pages"]) == (1 if breaks else 0)
    gone = [c for c in helm.calls if c.startswith("uninstall")]
    assert gone == ([] if breaks else ["uninstall atlas-report-web --wait"])
