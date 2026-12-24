"""身份凭据（X-Identity-Grant）：经 MCP 网关调服务时带上，说明这次按谁判、谁在用。

原生智能体每段装配时签发、写在传输层；CLI 智能体在打开会话时签发、随 MCP 配置下发给它。

    凭据 = base64url(JSON {t: 会话, a: 按谁判, u: 发起人, tenant: 租户})
           + "." + HMAC-SHA256 十六进制（密钥和网关共享，settings.mcp_identity_grant_secret）

网关验签后给上游写 X-Auth-Uid = 按谁判、X-Uid = 发起人、X-Thread-Id = 会话
（atlas_mcpgateway/invocation/grant.py 是验的那一边，算法相同、各自实现）。

★ 为什么要它：按谁判取决于智能体的权限类型（以 Agent 为权限是数字员工，以人为权限是使用者），
  只有 Atlas 知道；会话 Pod 跑的是不可信代码，请求头它想写什么都行，网关不能信没签过名的。
★ 原生的也要带：不带时网关只认得这把 Key 的主体，它不是数字员工，按人核对的上游会拒绝
  （TeamFlow 只许节点锁定的那个数字员工改表单，原先一律 403）。
★ 只说明身份，不授予服务：能用哪些服务、哪些工具仍按智能体的 Key 判。
★ 不设过期：CLI 会话只在打开时下发一次配置，可能挂起很久再接着用。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_tenancy import TenantScope

from ...outbound import current_identity

if TYPE_CHECKING:
    from ...settings import Settings

__all__ = ["GRANT_HEADER", "identity_grant", "sign_identity_grant"]

GRANT_HEADER = "X-Identity-Grant"


def sign_identity_grant(
    secret: str, *, thread: UUID | str, auth_uid: UUID | str, uid: UUID | str, tenant: UUID | str
) -> str:
    payload = json.dumps(
        {"t": str(thread), "a": str(auth_uid), "u": str(uid), "tenant": str(tenant)},
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    body = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    sig = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def identity_grant(settings: Settings, *, thread: UUID) -> str | None:
    """这一轮的身份凭据：会话、按谁判（这一轮的 auth-uid）、发起人、租户。没配密钥 = 不签。"""
    secret = settings.mcp_identity_grant_secret
    ident = current_identity()
    if secret is None or ident is None:
        return None
    return sign_identity_grant(
        secret.get_secret_value(),
        thread=thread,
        auth_uid=ident.auth_uid or ident.uid,
        uid=ident.uid,
        tenant=TenantScope.require(),
    )
