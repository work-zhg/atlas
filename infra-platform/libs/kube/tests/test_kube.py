import json
from typing import Any

import httpx
import pytest
from atlas_kube import KubeApi, KubeError


def _api(handle: Any, **kw: Any) -> KubeApi:
    return KubeApi("https://k8s", transport=httpx.MockTransport(handle), **kw)


async def test_token_is_read_for_every_call() -> None:
    """服务账号的令牌会轮换：记住第一次读到的，过期以后就全是 401。"""
    seen: list[str] = []
    tokens = iter(["t1", "t2"])

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        return httpx.Response(200, json={})

    api = _api(handle, token=lambda: next(tokens))
    await api.get("/a")
    await api.get("/b")
    assert seen == ["Bearer t1", "Bearer t2"]


async def test_namespace_path_params_and_patch_type() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    api = _api(handle)
    await api.namespace("atlas-sync").call("GET", "pods", labelSelector="app=x")
    await api.merge_patch("/api/v1/namespaces/n/configmaps/c", {"data": {"k": "v"}})
    assert str(seen[0].url) == "https://k8s/api/v1/namespaces/atlas-sync/pods?labelSelector=app%3Dx"
    assert seen[1].headers["content-type"] == "application/merge-patch+json"
    assert json.loads(seen[1].content) == {"data": {"k": "v"}}


async def test_errors_carry_the_status() -> None:
    api = _api(lambda _: httpx.Response(404, text="no such pod"))
    with pytest.raises(KubeError) as caught:
        await api.get("/x")
    assert caught.value.status == 404

    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(KubeError) as caught:
        await _api(down).get("/x")
    assert caught.value.status == 0


def test_in_cluster_outside_a_cluster(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KUBERNETES_SERVICE_HOST", raising=False)
    with pytest.raises(KubeError):
        KubeApi.in_cluster()
