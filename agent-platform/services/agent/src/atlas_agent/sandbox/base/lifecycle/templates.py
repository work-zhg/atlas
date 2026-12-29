from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

import yaml
from atlas_kube import KubeApi, KubeError
from sqlalchemy.ext.asyncio import AsyncSession

from ....db.models import SandboxTemplate, template_sha
from ....i18n import t
from ....repositories.sandbox import TemplateRepository
from .spec import TEMPLATE_CODE

if TYPE_CHECKING:
    from ....settings import Settings

__all__ = [
    "SHA_ANNOTATION",
    "KubeTemplatePublisher",
    "SandboxTemplates",
    "TemplateConflict",
    "TemplateNotFound",
    "TemplatePolicy",
    "TemplatePublisher",
    "TemplateRejected",
    "template_publisher",
]

logger = logging.getLogger(__name__)

SHA_ANNOTATION = "atlas/template-sha"


class TemplateRejected(ValueError):
    pass


class TemplateNotFound(LookupError):
    pass


class TemplateConflict(ValueError):
    pass


class TemplatePolicy:
    def check(self, text: str) -> None:
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise TemplateRejected(t("sandbox.badYaml", exc=exc)) from exc
        pod = _dig(doc, "spec", "template", "spec")
        if not isinstance(pod, dict):
            raise TemplateRejected(t("sandbox.templateSpec"))
        for key in ("hostNetwork", "hostPID", "hostIPC"):
            if pod.get(key):
                raise TemplateRejected(t("sandbox.hostNamespace", key=key))
        for vol in pod.get("volumes") or []:
            if isinstance(vol, dict) and "hostPath" in vol:
                raise TemplateRejected(t("sandbox.hostPath", vol=repr(vol.get("name"))))
        if pod.get("initContainers"):
            raise TemplateRejected(t("sandbox.noInitContainers"))
        containers = pod.get("containers") or []
        names = [c.get("name") for c in containers if isinstance(c, dict)]
        if names != ["sandbox"]:
            raise TemplateRejected(
                t(
                    "sandbox.oneContainer",
                    names=names,
                )
            )
        for where, ctx in _security_contexts(pod):
            if ctx.get("privileged"):
                raise TemplateRejected(t("sandbox.privileged", where=where))
        if not _has_seccomp(pod):
            raise TemplateRejected(t("sandbox.seccomp"))


def _dig(doc: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(doc, dict):
            return None
        doc = doc.get(key)
    return doc


def _security_contexts(pod: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    if isinstance(ctx := pod.get("securityContext"), dict):
        yield "Pod", ctx
    for c in pod.get("containers") or []:
        if isinstance(c, dict) and isinstance(ctx := c.get("securityContext"), dict):
            yield f"容器 {c.get('name')}", ctx


def _has_seccomp(pod: dict[str, Any]) -> bool:
    return any(isinstance(ctx.get("seccompProfile"), dict) for _, ctx in _security_contexts(pod))


class TemplatePublisher(Protocol):
    async def publish(self, template: SandboxTemplate) -> None: ...
    async def live_sha(self, server: str) -> str | None: ...


class KubeTemplatePublisher:
    def __init__(
        self,
        api: KubeApi,
        *,
        namespace: str = "opensandbox-system",
        rollout_timeout_s: float = 300.0,
        poll_s: float = 2.0,
    ) -> None:
        self._api = api
        self._ns = namespace
        self._timeout = rollout_timeout_s
        self._poll = poll_s

    async def publish(self, template: SandboxTemplate) -> None:
        server, sha = template.server, template.sha()
        await self._api.merge_patch(
            f"/api/v1/namespaces/{self._ns}/configmaps/opensandbox-{server}-template",
            {"data": {f"{server}.yaml": template.yaml}},
        )
        deploy = f"/apis/apps/v1/namespaces/{self._ns}/deployments/opensandbox-{server}"
        await self._api.merge_patch(
            deploy,
            {"spec": {"template": {"metadata": {"annotations": {SHA_ANNOTATION: sha[:16]}}}}},
        )
        await self._rolled_out(deploy)

    async def live_sha(self, server: str) -> str | None:
        try:
            cm = await self._api.get(
                f"/api/v1/namespaces/{self._ns}/configmaps/opensandbox-{server}-template"
            )
        except KubeError as exc:
            if exc.status == 404:
                return None
            raise
        text = (cm.get("data") or {}).get(f"{server}.yaml")
        return template_sha(text) if text is not None else None

    async def _rolled_out(self, path: str) -> None:
        deadline = time.monotonic() + self._timeout
        while True:
            d = await self._api.get(path)
            spec, status = d.get("spec") or {}, d.get("status") or {}
            want = int(spec.get("replicas", 1))
            if (
                int(status.get("observedGeneration", 0))
                >= int((d.get("metadata") or {}).get("generation", 0))
                and int(status.get("updatedReplicas", 0)) == want
                and int(status.get("availableReplicas", 0)) == want
                and int(status.get("replicas", 0)) == want
            ):
                return
            if time.monotonic() > deadline:
                raise KubeError(0, f"{path} 在 {self._timeout:.0f} 秒内没有滚动完成")
            await asyncio.sleep(self._poll)


def template_publisher(settings: Settings) -> TemplatePublisher | None:
    try:
        api = KubeApi.in_cluster()
    except KubeError:
        logger.info("不在集群里：沙箱模板可以查、修订，不能发布")
        return None
    return KubeTemplatePublisher(api, namespace=settings.opensandbox_namespace)


class SandboxTemplates:
    def __init__(
        self,
        session: AsyncSession,
        publisher: TemplatePublisher | None,
        *,
        policy: TemplatePolicy | None = None,
    ) -> None:
        self._session = session
        self._repo = TemplateRepository(session)
        self._publisher = publisher
        self._policy = policy or TemplatePolicy()

    async def create(
        self, code: str, description: str, server: str, text: str, *, by: UUID
    ) -> SandboxTemplate:
        if not TEMPLATE_CODE.match(code):
            raise TemplateRejected(t("sandbox.badTemplateCode", code=repr(code)))
        if not TEMPLATE_CODE.match(server):
            raise TemplateRejected(t("sandbox.badServerName", server=repr(server)))
        self._policy.check(text)
        if await self._repo.get(code) is not None:
            raise TemplateConflict(t("sandbox.templateExists", code=code))
        if any(t.server == server for t in await self._repo.list()):
            raise TemplateConflict(t("sandbox.serverTaken", server=server))
        template = SandboxTemplate(
            code=code, description=description, server=server, yaml=text, updated_by_uuid=by
        )
        self._repo.add(template)
        await self._session.flush()
        return template

    async def revise(
        self, code: str, text: str, description: str | None = None, *, by: UUID
    ) -> int:
        template = await self._get(code)
        self._policy.check(text)
        return template.revise(text, description, by=by)

    async def publish(self, code: str, *, by: UUID) -> SandboxTemplate:
        if self._publisher is None:
            raise KubeError(0, "这个部署没有配置模板发布（不在集群里）")
        template = await self._get(code)
        self._policy.check(template.yaml)
        version, sha = template.version, template.sha()
        await self._publisher.publish(template)
        template.mark_published(version, sha, at=datetime.now(UTC), by=by)
        return template

    async def get(self, code: str) -> SandboxTemplate:
        return await self._get(code)

    async def list(self) -> list[SandboxTemplate]:
        return await self._repo.list()

    async def drifted(self, code: str) -> bool | None:
        template = await self._get(code)
        if self._publisher is None or template.published_sha is None:
            return None
        live = await self._publisher.live_sha(template.server)
        return None if live is None else live != template.published_sha

    async def _get(self, code: str) -> SandboxTemplate:
        template = await self._repo.get(code)
        if template is None:
            raise TemplateNotFound(t("sandbox.noTemplate", code=code))
        return template
