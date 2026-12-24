"""API Key：调用凭据，决定能用哪些模型、限额多少。

    用户 Key    本人建，一人可以多把（用途名区分）；能选「公有 + 授权给自己或所在部门的私有」。
                只存摘要，原文只在创建、重置时给一次（管理员也看不到、不能重置）
    客户端 Key  应用（Atlas 建智能体时）或管理员建，按「类型 + 编码」幂等；
                管理员分配模型，不看授权。
                新智能体的 Key 建时默认分配全部公有模型（那一刻的快照，
                settings 可改成「等管理员分配」）。
                原文交 KMS 加密保存（应用要取原文）；重置后旧的再保留 10 分钟（正在跑的会话不断）
    限额        月预算（元，软上限）、每分钟请求数、有效期，都可以不设。管理员改个人 Key 的限额，
                定的是上限：本人只能在上限以内改，不填就跟着上限走
    有效模型    勾选的 ∩ 此刻允许的（用户 Key 还要看用户中心的授权、持有人是否在职）。网关只认它；
                授权收回、模型删除、改成私有时重算，用户中心那边的变化由定期任务补（jobs.py）

★ 改完递增 Key 版本号并广播被影响的摘要立即驱逐（ConfigNotifier），停用、删除、重置零时间窗生效。
"""

from __future__ import annotations

import logging
import secrets as pysecrets
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from sqlalchemy import ColumnElement, func, or_, select, true, type_coerce
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import AuditLog
from .crypto import CipherError
from .db.models import GwApiKey, KeyType
from .errors import Forbidden, Invalid, NotFound, Unavailable
from .kms import ModelSecrets
from .notify import ConfigNotifier
from .perms import SubjectModels, SubjectsCache
from .registry import ModelRegistry
from .shared.kernel import Interface, ModelCaps, key_digest

__all__ = ["KeyLimits", "KeyService", "mask"]

logger = logging.getLogger(__name__)

_CODE_MAX = 128
#: 客户端 Key 重置后旧的再保留多久
RESET_GRACE = timedelta(minutes=10)


def mask(tail: str | None) -> str | None:
    return f"sk-…{tail}" if tail else None


def _new_secret() -> str:
    return f"sk-{pysecrets.token_urlsafe(36)}"


def _digests_of(key: GwApiKey) -> list[str]:
    return [d for d in (key.secret_digest, key.prev_digest) if d]


@dataclass(frozen=True)
class KeyLimits:
    monthly_budget: Decimal | None = None
    rpm: int | None = None
    expires_at: datetime | None = None

    @classmethod
    def of(cls, key: GwApiKey) -> KeyLimits:
        return cls(key.monthly_budget, key.rpm, key.expires_at)

    @classmethod
    def cap_of(cls, key: GwApiKey) -> KeyLimits:
        """管理员给这把 Key 定的上限；客户端 Key 没有。"""
        return cls(key.cap_monthly_budget, key.cap_rpm, key.cap_expires_at)

    def within(self, cap: KeyLimits) -> KeyLimits:
        """本人要的限额：不能超过上限；没填的跟着上限走。"""
        return KeyLimits(
            _within(self.monthly_budget, cap.monthly_budget, lambda v: f"月预算最多 {v:f} 元"),
            _within(self.rpm, cap.rpm, lambda v: f"每分钟最多 {v} 次"),
            _within(
                self.expires_at, cap.expires_at, lambda v: f"有效期最晚到 {v:%Y-%m-%d %H:%M}（UTC）"
            ),
        )

    def moved(self, old: KeyLimits, new: KeyLimits) -> KeyLimits:
        """上限从 old 改成 new 以后的限额：本人自己定得更低的不动，其余跟着上限走。"""
        return KeyLimits(
            _moved(self.monthly_budget, old.monthly_budget, new.monthly_budget),
            _moved(self.rpm, old.rpm, new.rpm),
            _moved(self.expires_at, old.expires_at, new.expires_at),
        )


def _within[T: (Decimal, int, datetime)](
    value: T | None, cap: T | None, says: Callable[[T], str]
) -> T | None:
    if cap is None:
        return value
    if value is None:
        return cap
    if value > cap:
        raise Invalid(f"{says(cap)}：这是管理员定的上限，要调高请联系模型管理员")
    return value


def _moved[T: (Decimal, int, datetime)](value: T | None, old: T | None, new: T | None) -> T | None:
    if value is None or value == old or (new is not None and value > new):
        return new
    return value


class KeyService:
    def __init__(
        self,
        session: AsyncSession,
        registry: ModelRegistry,
        subjects: SubjectsCache,
        secrets: ModelSecrets,
    ) -> None:
        self.session = session
        self.registry = registry
        self.subjects = subjects
        self.secrets = secrets

    # ── 查 ─────────────────────────────────────────────────────────────

    async def get(self, uuid: UUID) -> GwApiKey:
        key = await self.session.scalar(select(GwApiKey).where(GwApiKey.uuid == uuid))
        if key is None:
            raise NotFound("Key 不存在")
        return key

    async def user_keys(self, uid: UUID) -> list[GwApiKey]:
        return list(
            await self.session.scalars(
                select(GwApiKey)
                .where(GwApiKey.key_type == "user", GwApiKey.user_uuid == uid)
                .order_by(GwApiKey.created_at)
            )
        )

    async def user_key(self, uid: UUID, key_uuid: UUID) -> GwApiKey:
        key = await self.get(key_uuid)
        if key.key_type != "user" or key.user_uuid != uid:
            raise NotFound("Key 不存在")
        return key

    async def client_key(self, client_type: str, client_code: str) -> GwApiKey | None:
        return await self.session.scalar(
            select(GwApiKey).where(
                GwApiKey.key_type == "client",
                GwApiKey.client_type == client_type,
                GwApiKey.client_code == client_code.strip(),
            )
        )

    async def page(
        self,
        *,
        key_type: str | None = None,
        client_type: str | None = None,
        status: str | None = None,
        q: str | None = None,
        limit: int,
        offset: int = 0,
    ) -> tuple[Sequence[GwApiKey], int]:
        """→ (这一页, 总数)，新建的在前。"""
        where: list[ColumnElement[bool]] = []
        if key_type:
            where.append(GwApiKey.key_type == key_type)
        if client_type:
            where.append(GwApiKey.client_type == client_type)
        if status:
            where.append(GwApiKey.status == status)
        if needle := (q or "").strip():
            where.append(
                or_(
                    GwApiKey.name.icontains(needle, autoescape=True),
                    GwApiKey.label.icontains(needle, autoescape=True),
                    GwApiKey.client_code.icontains(needle, autoescape=True),
                )
            )
        rows = await self.session.scalars(
            select(GwApiKey)
            .where(*where)
            .order_by(GwApiKey.created_at.desc(), GwApiKey.id.desc())
            .limit(limit)
            .offset(offset)
        )
        total = await self.session.scalar(select(func.count(GwApiKey.id)).where(*where))
        return rows.all(), int(total or 0)

    async def names(self, uuids: Collection[UUID]) -> dict[UUID, str]:
        """显示名：名字 · 用途。"""
        rows = await self.session.execute(
            select(GwApiKey.uuid, GwApiKey.name, GwApiKey.label).where(GwApiKey.uuid.in_(uuids))
        )
        return {uuid: f"{name} · {label}" if label else name for uuid, name, label in rows}

    async def counts_by_model(self) -> dict[str, int]:
        """每个模型被多少把 Key 勾选了。"""
        model = func.jsonb_array_elements_text(
            type_coerce(GwApiKey.models, postgresql.JSONB)
        ).table_valued("value")
        rows = await self.session.execute(
            select(model.c.value, func.count(GwApiKey.id))
            .select_from(GwApiKey)
            .join(model, true())
            .group_by(model.c.value)
        )
        return {name: count for name, count in rows}

    async def containing(self, model: str) -> list[GwApiKey]:
        """勾选了这个模型的 Key（JSON 数组包含）。"""
        jsonb = type_coerce(GwApiKey.models, postgresql.JSONB)
        return list(await self.session.scalars(select(GwApiKey).where(jsonb.contains([model]))))

    async def reveal(self, key: GwApiKey) -> str | None:
        """客户端 Key 的原文（应用取 Key 时）。KMS 连不上 → 503。"""
        if key.key_type != "client":
            return None
        try:
            return await self.secrets.client_key(key)
        except CipherError:
            logger.error("客户端 Key %s 的原文（旧列）解不开", key.uuid)
            return None

    # ── 能选什么、此刻能用什么 ─────────────────────────────────────────

    async def allowed(
        self, key_type: KeyType, user: UUID | None, *, fresh: bool = False
    ) -> dict[str, Any]:
        """能分配给这把 Key 的模型（停用的也算：网关会报「模型已停用」，不是「没分配」）。
        包括从模型市场添加的（可见范围按添加时选的）。"""
        models = await self.registry.catalog()
        users = [] if key_type == "client" else [str(user)]
        usable = await self._usable_by(users, fresh=fresh)
        return {n: m for n, m in models.items() if _allows(m, usable.get(str(user)), key_type)}

    async def _usable_by(self, users: Collection[str], *, fresh: bool) -> dict[str, SubjectModels]:
        """每个用户能用的私有模型；离职、停用、查不到的人不在结果里（什么都不能用）。"""
        infos = await self.subjects.infos(users, fresh=fresh)
        active = [u for u in users if (info := infos[u]) is not None and info.active]
        return await self.subjects.usable_many(active, fresh=fresh)

    async def refresh(self, keys: Sequence[GwApiKey], *, fresh: bool = False) -> int:
        """重算这些 Key 的有效模型：目录、持有人的状态和授权各取一次。→ 变了几把。"""
        if not keys:
            return 0
        models = await self.registry.catalog()
        users = {str(k.user_uuid) for k in keys if k.key_type == "user"}
        usable = await self._usable_by(users, fresh=fresh)
        changed = 0
        for key in keys:
            mine = usable.get(str(key.user_uuid))
            effective = [
                n
                for n in key.models or []
                if (m := models.get(n)) is not None and _allows(m, mine, key.key_type)
            ]
            if effective == list(key.effective_models or []):
                continue
            key.effective_models = effective
            changed += 1
            ConfigNotifier.mark(
                self.session,
                tenant=key.tenant_uuid,
                tenant_changed=False,
                keys_changed=True,
                evict_digests=_digests_of(key),
            )
        return changed

    async def refresh_after(self, keys: Sequence[GwApiKey], *, fresh: bool = False) -> int:
        """模型、授权已经改好了，顺带重算受影响的 Key。用户中心连不上不挡这次修改：
        定期任务会再算一遍（jobs.KeyRefresh）。"""
        try:
            return await self.refresh(keys, fresh=fresh)
        except Unavailable:
            logger.warning("重算 %d 把 Key 的有效模型失败，等定期任务", len(keys), exc_info=True)
            return 0

    async def _validate_models(self, key: GwApiKey, models: Sequence[str]) -> list[str]:
        models = list(dict.fromkeys(m.strip() for m in models if m.strip()))
        allowed = await self.allowed(key.key_type, key.user_uuid, fresh=True)
        bad = [m for m in models if m not in allowed]
        if bad:
            raise Invalid(f"不能选这些模型：{', '.join(bad)}", models=bad)
        return models

    # ── 用户 Key ───────────────────────────────────────────────────────

    async def create_user_key(
        self, uid: UUID, *, label: str, models: Sequence[str], limits: KeyLimits | None = None
    ) -> tuple[GwApiKey, str]:
        """本人建一把用户 Key，原文只在这次返回。"""
        info = await self.subjects.info(str(uid), fresh=True)
        if info is None or not info.active:
            raise Invalid("用户中心里找不到你，或账号已停用")
        key = GwApiKey(
            uuid=uuid7(),
            key_type="user",
            user_uuid=uid,
            name=info.name,
            label=(label or "我的 Key").strip()[:100],
            models=[],
            status="active",
            created_by=str(uid),
        )
        key.models = await self._validate_models(key, models)
        self._apply_limits(key, limits or KeyLimits())
        secret = await self._issue(key, keep_original=False)
        self.session.add(key)
        await self.session.flush()
        await self.refresh([key])
        AuditLog.record(
            self.session,
            actor=str(uid),
            action="key.create",
            target=_target(key),
            models=key.models,
        )
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=_digests_of(key),
        )
        return key, secret

    # ── 客户端 Key ─────────────────────────────────────────────────────

    async def ensure_client(
        self,
        *,
        client_type: str,
        client_code: str,
        name: str,
        actor: str,
        default_public: bool = False,
    ) -> tuple[GwApiKey, bool]:
        """→ (Key, 是否新建)。已存在就返回它（名字不同则改名）：应用重试不会重复创建。

        default_public：建时分配全部公有模型（那一刻的快照），马上能用；否则「待分配」。
        """
        client_code = client_code.strip()
        if not client_code or len(client_code) > _CODE_MAX:
            raise Invalid(f"客户端编码不能为空，且不超过 {_CODE_MAX} 个字符")
        found = await self.client_key(client_type, client_code)
        if found is not None:
            if name and name != found.name:
                found.name = name[:200]
            return found, False
        key = GwApiKey(
            uuid=uuid7(),
            key_type="client",
            client_type=client_type,
            client_code=client_code,
            name=(name or client_code)[:200],
            models=[],
            status="pending",
            created_by=actor,
        )
        if default_public:
            models = await self.registry.catalog()
            key.models = sorted(
                n
                for n, m in models.items()
                if m.visibility == "public"
                and m.enabled
                and ModelCaps.from_json(m.caps).serves(Interface.CHAT)
            )
            if key.models:
                key.status = "active"
                await self._issue(key, keep_original=True)
        self.session.add(key)
        try:
            async with self.session.begin_nested():
                await self.session.flush()
        except IntegrityError:
            # 并发创建了同一个客户端：用先建出来的那把
            found = await self.client_key(client_type, client_code)
            if found is None:
                raise
            return found, False
        await self.refresh([key])
        AuditLog.record(
            self.session,
            actor=actor,
            action="key.client.create",
            target=_target(key),
            models=key.models,
        )
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=_digests_of(key),
        )
        return key, True

    async def rename_client(self, key: GwApiKey, name: str) -> None:
        key.name = name[:200]

    # ── 共用 ───────────────────────────────────────────────────────────

    async def assign(self, key: GwApiKey, models: Sequence[str], *, actor: str) -> str | None:
        """改勾选的模型。待分配的客户端 Key 第一次分配时生成原文 → 返回它；否则 None。"""
        key.models = await self._validate_models(key, models)
        secret: str | None = None
        if key.status == "pending" and key.models:
            secret = await self._issue(key, keep_original=True)
            key.status = "active"
        await self.refresh([key])
        AuditLog.record(
            self.session, actor=actor, action="key.assign", target=_target(key), models=key.models
        )
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=_digests_of(key),
        )
        return secret

    async def update(
        self,
        key: GwApiKey,
        *,
        label: str | None = None,
        models: Sequence[str] | None = None,
        limits: KeyLimits | None = None,
        actor: str,
    ) -> str | None:
        """limits：客户端 Key 由管理员定；个人 Key 是本人改，要在管理员定的上限以内。"""
        secret = None
        if label is not None:
            key.label = label.strip()[:100]
        if limits is not None:
            self._apply_limits(key, limits.within(KeyLimits.cap_of(key)))
        if models is not None:
            secret = await self.assign(key, models, actor=actor)
        else:
            ConfigNotifier.mark(
                self.session,
                tenant=key.tenant_uuid,
                tenant_changed=False,
                keys_changed=True,
                evict_digests=_digests_of(key),
            )
        return secret

    async def cap(self, key: GwApiKey, cap: KeyLimits, *, actor: str) -> None:
        """管理员给个人 Key 定上限。本人自己定得更低的不动，其余跟着上限走。"""
        if key.key_type != "user":
            raise Invalid("客户端 Key 直接改限额，没有上限")
        _check_limits(cap)
        limits = KeyLimits.of(key).moved(KeyLimits.cap_of(key), cap)
        key.cap_monthly_budget = cap.monthly_budget
        key.cap_rpm = cap.rpm
        key.cap_expires_at = cap.expires_at
        self._apply_limits(key, limits)
        AuditLog.record(
            self.session,
            actor=actor,
            action="key.cap",
            target=_target(key),
            monthly_budget=None if cap.monthly_budget is None else str(cap.monthly_budget),
            rpm=cap.rpm,
            expires_at=cap.expires_at.isoformat() if cap.expires_at else None,
        )
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=_digests_of(key),
        )

    async def reset(self, key: GwApiKey, *, actor: str) -> str:
        """生成新原文。客户端 Key 的旧原文再保留 10 分钟；用户 Key 的旧原文立即失效。"""
        if key.status == "pending":
            raise Invalid("这把 Key 还没有分配模型，没有可重置的 Key")
        evict = _digests_of(key)
        if key.key_type == "client" and key.secret_digest:
            key.prev_digest, key.prev_until = key.secret_digest, datetime.now(UTC) + RESET_GRACE
        secret = await self._issue(key, keep_original=key.key_type == "client")
        evict.extend(_digests_of(key))
        AuditLog.record(self.session, actor=actor, action="key.reset", target=_target(key))
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=evict,
        )
        return secret

    async def block(self, key: GwApiKey, *, reason: str = "", actor: str) -> None:
        if key.status == "pending":
            raise Invalid("这把 Key 还没有分配模型，不需要停用")
        evict = _digests_of(key)
        key.status = "blocked"
        key.block_reason = reason.strip()[:200]
        key.prev_digest = key.prev_until = None
        AuditLog.record(
            self.session,
            actor=actor,
            action="key.block",
            target=_target(key),
            reason=key.block_reason,
        )
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=evict,
        )

    async def unblock(self, key: GwApiKey, *, actor: str) -> None:
        if key.status != "blocked":
            return
        key.status = "active"
        key.block_reason = ""
        AuditLog.record(self.session, actor=actor, action="key.unblock", target=_target(key))
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=_digests_of(key),
        )

    async def delete(self, key: GwApiKey, *, actor: str) -> None:
        evict = _digests_of(key)
        tenant_uuid = key.tenant_uuid
        AuditLog.record(self.session, actor=actor, action="key.delete", target=_target(key))
        await self.session.delete(key)
        await self.session.flush()
        ConfigNotifier.mark(
            self.session,
            tenant=tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=evict,
        )

    def ensure_owner(self, key: GwApiKey, uid: UUID) -> None:
        if key.key_type != "user" or key.user_uuid != uid:
            raise Forbidden("只能操作自己的 Key")

    # ── 小步骤 ─────────────────────────────────────────────────────────

    async def _issue(self, key: GwApiKey, *, keep_original: bool) -> str:
        """生成原文：存摘要和末 4 位；客户端 Key 还交 KMS 加密存原文（应用要取）。"""
        secret = _new_secret()
        key.secret_digest = key_digest(secret)
        key.secret_tail = secret[-4:]
        key.secret_kms = await self.secrets.seal_client_key(secret) if keep_original else None
        key.secret = None
        key.rotated_at = datetime.now(UTC)
        return secret

    @staticmethod
    def _apply_limits(key: GwApiKey, limits: KeyLimits) -> None:
        _check_limits(limits)
        key.monthly_budget = limits.monthly_budget
        key.rpm = limits.rpm
        key.expires_at = limits.expires_at


def _check_limits(limits: KeyLimits) -> None:
    if limits.monthly_budget is not None and limits.monthly_budget < 0:
        raise Invalid("月预算不能是负数")
    if limits.rpm is not None and limits.rpm < 1:
        raise Invalid("每分钟请求数至少是 1")


def _allows(model: Any, usable: SubjectModels | None, key_type: KeyType) -> bool:
    """这把 Key 能不能用这个模型。客户端 Key 由管理员分配，不看授权；usable 为空 = 持有人已离职。"""
    if key_type == "client":
        return True
    return usable is not None and (model.visibility == "public" or usable.allows(model.name))


def _target(key: GwApiKey) -> str:
    if key.key_type == "user":
        return f"key:user:{key.user_uuid}:{key.uuid}"
    return f"key:client:{key.client_type}:{key.client_code}"
