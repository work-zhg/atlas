from __future__ import annotations

import json
from typing import Annotated
from uuid import UUID

from atlas_tenancy import TenantScope
from fastapi import APIRouter, Header, Request, Response

from ..errors import Invalid, Unauthorized
from ..i18n import t
from .deps import CodeRepoDep, SessionDep

__all__ = ["router"]

router = APIRouter(prefix="/hooks/v1", tags=["hooks"])

MAX_BODY = 5 * 1024 * 1024
_HEADS = "refs/heads/"
_NOTHING = "0" * 7


async def _body(request: Request) -> bytes:
    out = bytearray()
    async for chunk in request.stream():
        out += chunk
        if len(out) > MAX_BODY:
            raise Invalid("PUSH_INVALID", t("push.tooLarge"))
    return bytes(out)


def _newest(body: bytes) -> str | None:
    try:
        said = json.loads(body)
        ref, commit = str(said["ref"]), str(said["after"])
        default = str(said["repository"]["default_branch"])
    except (ValueError, KeyError, TypeError) as exc:
        raise Invalid("PUSH_INVALID", t("push.unreadable")) from exc
    if ref != f"{_HEADS}{default}" or commit.startswith(_NOTHING):
        return None
    return commit


@router.post("/{tenant}/{repo_uuid}", status_code=204)
async def pushed(
    tenant: UUID,
    repo_uuid: UUID,
    request: Request,
    cr: CodeRepoDep,
    session: SessionDep,
    x_gitea_signature: Annotated[str, Header()] = "",
) -> Response:
    """代码托管实例在有人推送时调。先核对签名，再把默认分支的最新提交转给登记这个仓库的系统。

    只在集群内。转没转到都回 204：通知丢了，对方会自己来问。
    """
    body = await _body(request)
    if not cr.pushes.signed(tenant, repo_uuid, body, x_gitea_signature):
        raise Unauthorized("BAD_SIGNATURE", t("push.badSignature"))
    TenantScope.bind(tenant)
    commit = _newest(body)
    if commit is not None:
        await cr.pushes.forward(session, repo_uuid, commit)
    return Response(status_code=204)
