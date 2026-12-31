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
    return {
        name: deployment.render(service, deployment.values(service))
        for name, service in deployment.services.items()
    }


def test_nothing_of_kms_is_let_in(objects: dict[str, list[dict[str, Any]]]) -> None:
    assert [o for o in objects["kms"] if o["kind"] == "Ingress"] == []


def test_one_version_is_put_everywhere(objects: dict[str, list[dict[str, Any]]]) -> None:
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
    views = {
        d: "views.host" in json.loads(d.values(d.services["monitoring"])["params"])
        for d in (small, everything)
    }
    assert views == {small: False, everything: True}
    no_metrics = Deployment(SAMPLES, without=frozenset({"monitoring"}))
    urls = {
        d: "prometheus.base_url" in json.loads(d.values(d.services["report"])["params"])
        for d in (no_metrics, everything)
    }
    assert urls == {no_metrics: False, everything: True}


def test_an_address_nobody_gave_stops_everything() -> None:
    with pytest.raises(SystemExit, match="__PUBLIC_ORIGIN__"):
        Deployment({"__HOST_IP__": "x"}).fill("a: __HOST_IP__\nb: __PUBLIC_ORIGIN__")


class FakeHelm:
    def __init__(self, real: Any) -> None:
        self.real = real
        self.installed: dict[str, dict[str, Any]] = {}
        self.history: dict[str, list[str]] = {}
        self.manifest = ""
        self.breaks = False
        self.calls: list[str] = []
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
        (["superseded", "deployed"], "rollback atlas-report 2"),
        (["deployed", "failed"], "rollback atlas-report 1"),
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
    helm.history[report.release] = ["deployed", "pending-upgrade"]
    change = Change(report, deployment.values(report), ["上一次没做完"], "pending-upgrade")
    assert _cluster(deployment, monkeypatch).update(change) is None
    moves = [c for c in helm.calls if c.startswith(("rollback", "upgrade"))]
    assert [m.split()[0] for m in moves] == ["rollback", "upgrade"]


@pytest.mark.parametrize(
    ("status", "order"),
    [
        ("deployed", ["kubectl", "kubectl", "kubectl", "upgrade"]),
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
    _install(helm, deployment, report)
    helm.applied = ["atlas-report", "atlas-kms"]
    assert _reasons(_cluster(deployment, monkeypatch)) == ["还带着以前 kubectl apply 的字段"]
    change = Change(report, deployment.values(report), ["…"], status)
    assert _cluster(deployment, monkeypatch).update(change) is None
    moves = [c for c in helm.calls if c.startswith(("kubectl", "upgrade"))]
    assert [m.split()[0] for m in moves] == order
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
    assert f"listen {port['containerPort']};" in (ROOT / "docker/pages/nginx.conf").read_text()
    [service_port] = made["Service"]["spec"]["ports"]
    assert service_port["targetPort"] == port["name"]
    routes = yaml.safe_load((ROOT / "infra-platform/gateway/routes.yaml").read_text("utf-8"))
    wanted = {f"{s['name']}.internal.techstz.com" for s in routes["services"] if s["kind"] == "ui"}
    rules = made["Ingress"]["spec"]["rules"]
    assert {r["host"] for r in rules} == wanted
    to = [r["http"]["paths"][0]["backend"]["service"]["port"]["number"] for r in rules]
    assert set(to) == {service_port["port"]}


def test_every_service_answers_on_the_same_port(
    objects: dict[str, list[dict[str, Any]]],
) -> None:
    made = [o for found in objects.values() for o in found]
    services = {o["metadata"]["name"]: o["spec"]["ports"] for o in made if o["kind"] == "Service"}
    assert services
    for ports in services.values():
        assert [(p["port"], p["targetPort"]) for p in ports] == [(8080, "http")]
    rules = [r for o in made if o["kind"] == "Ingress" for r in o["spec"]["rules"]]
    to = [p["backend"]["service"]["port"]["number"] for r in rules for p in r["http"]["paths"]]
    assert set(to) == {8080}


def test_the_images_of_an_old_version_are_kept_too(
    helm: FakeHelm, deployment: Deployment, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = deployment.services["pages"]
    _install(helm, deployment, pages)
    images = [{"repository": f"x/atlas-{n}", "tag": n, "digest": ""} for n in ("web", "report-web")]
    old = {"service": "pages", "sites": {i["tag"]: {"port": 1, "image": i} for i in images}}
    helm.installed[pages.release] = old
    cluster = _cluster(deployment, monkeypatch)
    assert release.in_use(cluster) == ["x/atlas-report-web:report-web", "x/atlas-web:web"]
    [change] = cluster.plan(["pages"])
    assert change.reasons[0].startswith("镜像 ？ → ")


@pytest.mark.parametrize("breaks", [False, True])
def test_the_old_pods_go_only_after_the_new_one_is_up(
    helm: FakeHelm, deployment: Deployment, monkeypatch: pytest.MonkeyPatch, breaks: bool
) -> None:
    helm.history["atlas-report-web"] = ["deployed"]
    helm.breaks = breaks
    monkeypatch.setattr(Cluster, "verify", lambda self, changes: None)
    assert release.apply(_cluster(deployment, monkeypatch), ["pages"]) == (1 if breaks else 0)
    gone = [c for c in helm.calls if c.startswith("uninstall")]
    assert gone == ([] if breaks else ["uninstall atlas-report-web --wait"])
