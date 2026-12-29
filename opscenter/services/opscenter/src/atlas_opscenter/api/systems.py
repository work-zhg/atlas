from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from atlas_ucclient import LevelName
from fastapi import APIRouter, Request, Response

from ..access import AccessPolicy, required_level
from ..audit import AuditLog
from ..errors import Forbidden, Invalid, NotFound, Upstream
from ..gateway import CallFailed, SystemOut, proxy_rule, sent_as_is, stamp_of
from ..i18n import t
from ..tenants import BackfillOut, TenantOps
from .deps import CatalogDep, ClientDep, PrincipalDep, SessionDep, SettingsDep, TenantWriteDep

router = APIRouter(prefix="/api/systems", tags=["systems"])

_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]


class DeployedSystemOut(SystemOut):
    key_configured: bool
    settings_level: LevelName


@router.get("")
async def list_systems(
    _: PrincipalDep, client: ClientDep, settings: SettingsDep
) -> list[DeployedSystemOut]:
    return [
        {
            **e.view(),
            "key_configured": bool(settings.system_keys.get(e.code)),
            "settings_level": required_level(e, "PUT", "/configs/x").code,
        }
        for e in client.registry.all()
        if e.deployed
    ]


@router.post("/{system}/backfill", status_code=202)
async def backfill(
    system: str, p: TenantWriteDep, session: SessionDep, client: ClientDep
) -> BackfillOut:
    """新登记的系统：对现有每个租户发起一个「这个系统创建」的操作（创建能重做，补多了也没事）。
    → {started, skipped}：skipped 是还有进行中操作、这次没补的企业代码，之后再补一次。"""
    return await TenantOps(session, client).backfill(system, p.who)


@router.api_route("/{system}/proxy/{path:path}", methods=_METHODS, response_class=Response)
async def proxy(
    system: str,
    path: str,
    request: Request,
    p: PrincipalDep,
    session: SessionDep,
    client: ClientDep,
    catalog: CatalogDep,
) -> Response:
    entry = client.registry.get(system)
    if entry is None:
        raise NotFound("SYSTEM_NOT_FOUND", t("system.notRegistered", system=system))
    method = request.method.upper()
    sub = "/" + path.lstrip("/")
    if not sent_as_is(sub):
        raise Invalid("BAD_PATH", t("request.badPath"))
    rule = proxy_rule(entry, method, sub)
    if rule is None:
        raise Forbidden(
            "NOT_ALLOWED", t("request.notAllowed", entry_name=entry.name, method=method, sub=sub)
        )
    module = catalog.for_proxy(entry, rule)
    AccessPolicy.require(p, module, required_level(entry, method, sub))
    write = method != "GET"
    body = await request.body()
    content_type = request.headers.get("content-type")
    stamp = stamp_of(p.user_uuid, p.name, idempotency_key=uuid4() if write else None)
    try:
        reply = await client.request(
            system,
            method,
            sub,
            body=body,
            content_type=content_type,
            params=dict(request.query_params),
            stamp=stamp,
        )
    except CallFailed as exc:
        raise Upstream("UPSTREAM_UNAVAILABLE", exc.message) from exc
    if write:
        AuditLog.record(
            session,
            p.who,
            f"system.{method.lower()}",
            module=module.code,
            target=f"{system} {sub}"[:200],
            detail=_summary(body, content_type),
            result="OK" if reply.status < 400 else "FAILED",
        )
    return Response(
        content=reply.body, status_code=reply.status, media_type=reply.content_type or None
    )


def _summary(body: bytes, content_type: str | None) -> dict[str, Any] | None:
    if not body:
        return None
    if content_type and content_type.startswith("application/json") and len(body) <= 16_384:
        try:
            data = json.loads(body)
        except ValueError:
            return {"bytes": len(body)}
        return data if isinstance(data, dict) else {"body": data}
    return {"bytes": len(body), "content_type": (content_type or "").split(";")[0]}
