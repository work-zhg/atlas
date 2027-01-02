from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx
from atlas_base import spelled
from atlas_servicekit import internal_client
from atlas_tenancy import TenantScope, tenant_headers

from ..check.reviewer import ModelUnavailable
from ..i18n import t
from ..settings import SkillSettings

__all__ = ["CheckModel"]

logger = logging.getLogger(__name__)

CLIENT_TYPE = "Service"
CLIENT_CODE = "skill-check"
_APP = "skill"
_KEY_TTL_S = 60.0
_MAX_TOKENS = 4096
_THINKING_TOKENS = 4096
_RETRIES = 2


@dataclass(frozen=True)
class _Access:
    key: str
    model: str
    thinking: str


class CheckModel:
    def __init__(
        self,
        platform_url: str,
        gateway_url: str,
        *,
        timeout_s: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._platform = internal_client(
            "modelgateway", platform_url, timeout=10.0, transport=transport
        )
        self._gateway = internal_client(
            "llmgateway", gateway_url, timeout=timeout_s, transport=transport
        )
        self._configured = bool(platform_url and gateway_url)
        self._known: dict[UUID, tuple[float, _Access]] = {}

    @classmethod
    def of(cls, settings: SkillSettings) -> CheckModel:
        return cls(
            settings.model_platform_url,
            settings.model_gateway_url,
            timeout_s=settings.model_timeout_s,
        )

    async def aclose(self) -> None:
        await self._platform.aclose()
        await self._gateway.aclose()

    async def ask(self, system: str, user: str) -> str:
        if not self._configured:
            raise ModelUnavailable(t("model.notConfigured"))
        access = await self._access()
        for attempt in range(_RETRIES + 1):
            try:
                r = await self._gateway.post(
                    "/universal/v1/messages",
                    headers={
                        "Authorization": f"Bearer {access.key}",
                        "anthropic-version": "2023-06-01",
                    },
                    json=_body(access, system, user),
                )
            except httpx.HTTPError as exc:
                logger.warning("安全检查调模型失败：%s", type(exc).__name__)
                continue
            if r.status_code == 401 and attempt == 0:
                access = await self._access(fresh=True)
                continue
            if r.status_code < 400:
                return "".join(
                    str(b.get("text") or "")
                    for b in r.json().get("content") or ()
                    if b.get("type") == "text"
                )
            logger.warning("安全检查调模型失败：HTTP %d %s", r.status_code, r.text[:300])
            if r.status_code < 500 and r.status_code != 429:
                break
        raise ModelUnavailable(t("model.callFailed", model=access.model))

    async def _access(self, *, fresh: bool = False) -> _Access:
        tenant = TenantScope.require()
        known = self._known.get(tenant)
        if not fresh and known is not None and time.monotonic() - known[0] < _KEY_TTL_S:
            return known[1]
        found = await self._credential()
        if found is None:
            name = t("model.clientName")
            await self._platform_call(
                "PUT", "", json={"name": str(name), "translations": spelled(name=name)}
            )
            found = await self._credential()
        models = [
            m
            for m in (found or {}).get("models") or ()
            if "chat" in (m.get("interfaces") or ("chat",)) and m.get("status") != "unavailable"
        ]
        if found is None or not found.get("key") or not models:
            raise ModelUnavailable(t("model.notAssigned"))
        chosen = min(models, key=lambda m: _thinking(m) == "always_on")
        access = _Access(str(found["key"]), str(chosen["name"]), _thinking(chosen))
        self._known[tenant] = (time.monotonic(), access)
        return access

    async def _credential(self) -> dict[str, Any] | None:
        return await self._platform_call("GET", "/credential")

    async def _platform_call(self, method: str, path: str, *, json: Any = None) -> Any:
        url = f"/api/v1/keys/clients/{quote(CLIENT_TYPE)}/{quote(CLIENT_CODE)}{path}"
        try:
            r = await self._platform.request(
                method, url, json=json, headers={**tenant_headers(), "X-Caller-App": _APP}
            )
        except httpx.HTTPError as exc:
            raise ModelUnavailable(t("model.platformDown")) from exc
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            logger.warning("取安全检查用的模型失败：HTTP %d %s", r.status_code, r.text[:300])
            raise ModelUnavailable(t("model.platformDown"))
        return r.json()


def _thinking(model: Mapping[str, Any]) -> str:
    return str((model.get("capabilities") or {}).get("thinking") or "none")


def _body(access: _Access, system: str, user: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": access.model,
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "max_tokens": _MAX_TOKENS,
        "temperature": 0,
    }
    if access.thinking == "always_on":
        body["max_tokens"] += _THINKING_TOKENS
    elif access.thinking == "optional":
        body["thinking"] = {"type": "disabled"}
    return body
