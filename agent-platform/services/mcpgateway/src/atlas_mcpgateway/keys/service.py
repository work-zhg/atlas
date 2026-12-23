"""ApiKeys：API Key 的唯一入口（c4-model/mcpgateway/code-keys.html）。Key 本身是权限主体。

    用户 Key     本人申请，一人一把；给 Claude Code、Cursor 这类外部客户端用
    智能体 Key   应用调接口创建（Atlas 新建智能体时，客户端类型 Agent、编码 = 智能体 id），
                 按客户端类型 + 编码唯一；管理员也可以在页面上为还没有 Key 的智能体补申请

    申请   授权在用户中心登记主体（数字员工，负责人 = 申请人 / 智能体的负责人）→ 生成原文
    重置   只换原文，主体和授权不变；旧原文立即失效
    停用   网关拒绝这把 Key 的所有调用；授权保留，启用后恢复
    删除   停用用户中心里的主体（主体停用后用户中心对它一律回「无权限」），删掉 Key

★ 不直接调用户中心：登记、停用主体是授权的事（主体就是为了被授权才存在的）。
★ 申请后马上能调公开服务；私有服务要服务所有者或管理员给 Key 分配权限。所以没有「待分配」状态。
★ 认 Key 只按原文的摘要。用户 Key 只在申请、重置时把原文返回一次，不存原文；
  智能体 Key 的原文交 KMS 加密存（mcp.client-key，Atlas 要取），不在页面上返回，应用经内部接口获取。
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Sequence
from uuid import UUID

from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.authorization import Authorization
from ..audit import AuditLog
from ..db.models import ApiKey
from ..errors import Conflict, Invalid, NotFound, Unavailable
from ..kms import CLIENT_KEY, seal
from .owner import KeyOwner
from .repository import ApiKeyRepository
from .secret import KeySecret

logger = logging.getLogger(__name__)

__all__ = ["ApiKeys"]


class ApiKeys:
    def __init__(
        self, session: AsyncSession, subjects: Authorization, kms: KmsClient | None = None
    ) -> None:
        """kms：申请、重置、取智能体 Key 原文时要；数据面只认 Key，不给。"""
        self.session = session
        self._repo = ApiKeyRepository(session)
        self._subjects = subjects
        self._kms = kms

    # ── 查询

    async def get(self, uuid: UUID) -> ApiKey:
        row = await self._repo.get(uuid)
        if row is None:
            raise NotFound("API Key 不存在", key=str(uuid))
        return row

    async def user_key(self, uid: UUID) -> ApiKey | None:
        return await self._repo.owned_by(KeyOwner.user(uid))

    async def client_key(self, client_type: str, client_code: str) -> ApiKey | None:
        if not client_code.strip():
            return None
        return await self._repo.owned_by(KeyOwner.client(client_type, client_code))

    async def authenticate(self, secret: str) -> ApiKey | None:
        """数据面：原文 → 正常的 Key（按摘要查）。停用、重置立即生效（每个请求查库，不缓存）。"""
        return await self._repo.authenticate(KeySecret(secret).digest)

    async def reveal(self, key: ApiKey) -> str | None:
        """智能体 Key 的原文（应用来取）。KMS 连不上 → 503；被拒、解不开 → None（记错误日志）。"""
        if key.key_type != "client":
            return None
        if key.secret_kms:
            try:
                return (await self._need_kms().decrypt(key.secret_kms)).get_secret_value()
            except KmsError as exc:
                if exc.kind is KmsErrorKind.UNAVAILABLE:
                    raise Unavailable("密钥管理服务暂不可用", code="KMS_UNAVAILABLE") from exc
                logger.error("智能体 Key %s 的原文解不开：%s", key.uuid, exc)
                return None
        return key.secret  # 迁移期间的旧列

    async def page(
        self,
        *,
        key_type: str | None = None,
        status: str | None = None,
        q: str | None = None,
        client_codes: Collection[str] = (),
        mine: UUID | None = None,
        limit: int,
        offset: int = 0,
    ) -> tuple[Sequence[ApiKey], int]:
        """→ (这一页, 总数)。新申请的在前；给了 mine（用户 uid）的，他自己的那把排在最前。"""
        return await self._repo.page(
            key_type=key_type,
            status=status,
            q=q,
            client_codes=client_codes,
            mine=mine,
            limit=limit,
            offset=offset,
        )

    async def by_subjects(self, uids: Iterable[str]) -> dict[str, ApiKey]:
        """主体 uid → Key：授权只认主体，管理接口拿主体来换 Key。不是 Key 的主体不在结果里。"""
        wanted = [UUID(u) for u in dict.fromkeys(uids) if _is_uuid(u)]
        if not wanted:
            return {}
        return {str(k.subject_uid): k for k in await self._repo.by_subjects(wanted)}

    # ── 申请

    async def apply(self, uid: UUID, *, actor: str) -> tuple[ApiKey, str]:
        """本人申请用户 Key：一人一把，原文只在这次返回。"""
        if await self.user_key(uid) is not None:
            raise Conflict("你已经有一把用户 Key，需要新的请重置")
        info = await self._subjects.person(str(uid))
        if info is None or info.get("status") != "active":
            raise Invalid("用户中心里找不到你，或账号已停用")
        if info.get("user_type") == "digital":
            raise Invalid("数字员工不能申请用户 Key")
        name = str(info.get("name") or info.get("account") or uid)
        key = ApiKey.of(KeyOwner.user(uid), name)
        secret = await self._create(
            key, owner=str(uid), subject_name=f"MCP Key · {name}", actor=actor
        )
        return key, secret

    async def ensure_client(
        self, *, client_type: str, client_code: str, name: str, owner: str, actor: str
    ) -> tuple[ApiKey, bool]:
        """→ (Key, 是否新建)。已存在就返回它（名字不同则改名）：应用重试不会重复创建。

        owner：用户中心主体的负责人（必须是人，Atlas 给智能体的负责人）。
        """
        whose = KeyOwner.client(client_type, client_code)
        found = await self._repo.owned_by(whose)
        if found is not None:
            if name and name != found.name:
                found.name = name[:200]
            return found, False
        key = ApiKey.of(whose, name or whose.client_code or "")
        try:
            await self._create(
                key, owner=owner, subject_name=f"MCP · {key.name}", actor=actor, nested=True
            )
        except IntegrityError:
            # 并发创建了同一个客户端：用先建出来的那把
            found = await self._repo.owned_by(whose)
            if found is None:
                raise
            return found, False
        return key, True

    async def _create(
        self, key: ApiKey, *, owner: str, subject_name: str, actor: str, nested: bool = False
    ) -> str:
        """→ 原文。"""
        # ★ 主体按 Key 的 uuid 幂等登记、先登记主体再写库：写库失败后重试拿到的是同一个主体
        key.subject_uid = UUID(
            await self._subjects.register_subject(
                ref=f"key:{key.uuid}", name=subject_name, owner=owner
            )
        )
        secret = await self._issue(key)
        key.status, key.created_by = "active", actor
        await self._repo.add(key, nested=nested)
        AuditLog.record(self.session, actor=actor, action="key.create", target=key.target)
        return secret

    async def _issue(self, key: ApiKey) -> str:
        """生成原文（存摘要和末 4 位）；智能体 Key 还交 KMS 加密存原文。→ 原文。"""
        secret = key.rotate()
        if key.key_type == "client":
            key.secret_kms = await seal(self._need_kms(), CLIENT_KEY, secret)
        return secret

    def _need_kms(self) -> KmsClient:
        if self._kms is None:
            raise RuntimeError("ApiKeys 没有给 KMS：申请、重置、取原文要用")
        return self._kms

    # ── 重置、停用、删除

    async def reset(self, key: ApiKey, *, actor: str) -> str:
        secret = await self._issue(key)
        AuditLog.record(self.session, actor=actor, action="key.reset", target=key.target)
        return secret

    async def block(self, key: ApiKey, *, actor: str) -> None:
        key.block()
        AuditLog.record(self.session, actor=actor, action="key.block", target=key.target)

    async def unblock(self, key: ApiKey, *, actor: str) -> None:
        key.unblock()
        AuditLog.record(self.session, actor=actor, action="key.unblock", target=key.target)

    async def rename(self, key: ApiKey, name: str) -> None:
        key.name = (name or key.client_code or key.name)[:200]

    async def delete(self, key: ApiKey, *, actor: str) -> None:
        """停用用户中心里的主体，让它的授权全部失效；再删掉 Key。"""
        await self._subjects.set_subject_active(str(key.subject_uid), False)
        AuditLog.record(self.session, actor=actor, action="key.delete", target=key.target)
        await self._repo.delete(key)


def _is_uuid(value: str) -> bool:
    try:
        UUID(value)
    except ValueError:
        return False
    return True
