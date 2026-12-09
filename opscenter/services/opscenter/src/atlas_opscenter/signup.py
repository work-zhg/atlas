"""自助注册（c4-model/opscenter/code-signup.html、design-tenant-signup.html）。

来访者在统一登录页自己注册一个企业，注册人就是这个企业的首个管理员。这里不自己建企业：把注册表单和
运营人员定好的「注册方案」合成一个开通请求（发起人 = 自助注册），交给租户领域（tenants.py），走和
运营人员开通完全一样的步骤。

    SignupService   唯一入口。给注册页（不用登录）：是否开放、查企业代码、提交、凭回执查结果；
                    给运营人员（租户模块：看要只读，改要读写）：看、改注册设置，看注册记录
    SignupPlan      新企业的标准配置；和表单合成开通请求。浏览器只给企业名、企业代码、姓名、账号、
                    密码，开通哪些应用、份额多少一律取自方案
    SignupLimits    限频和每天封顶的数字
    CodePolicy      企业代码的格式和保留名单（有没有被占用问用户中心）
    SignupGate      按 IP 限频、全平台每天封顶

★ 不做身份验证，提交即开通：滥用靠入口开关、IP 限频、每天封顶、试用期和事后处理。换着 IP 就能
  绕过限频，每天封顶才是开出来总量的真正上限。
★ 密码只在 SignupForm 里，交给租户领域那一次之后不再出现：注册记录、开通操作、审计、日志里都没有。
★ 限频计数在开通之前单独提交：开通被用户中心拒绝时整个请求回滚，计数不跟着丢。
★ 注册记录不存状态，按开通操作算；回执只存 SHA-256；用户中心拒绝时不留记录。
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from atlas_jobs import Job, JobContext, NoParams
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .access import TENANT_MODULE
from .audit import Who, record
from .db.models import (
    OperationStep,
    SignupCounter,
    SignupRecord,
    SignupSettingsRow,
    TenantOperation,
)
from .db.types import utcnow
from .errors import Conflict, Forbidden, Invalid, NotFound, OpsError, TooMany
from .gateway import Capability, OpsClient, stamp_of
from .setup import LEGACY_SKILLS_ITEM, SKILLS_ITEM, Selection, SetupCatalog, parse_selection
from .tenants import Initiator, OpenRequest, TenantOps

__all__ = [
    "SIGNUP_WHO",
    "CodePolicy",
    "SignupCounterSweep",
    "SignupForm",
    "SignupLimits",
    "SignupPlan",
    "SignupService",
    "SignupStatus",
]

logger = logging.getLogger(__name__)

#: 自助注册发起的操作、审计里记的「谁」：没有运营人员
SIGNUP_WHO = Who(None, "自助注册")

#: 企业代码的格式（和用户中心的 TENANT_CODE_RE 一致）
CODE_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
CODE_RULE = "企业代码：小写字母开头，可以用小写字母、数字和 -，2–32 位"
#: 内置保留的企业代码；系统登记里各系统的编码运行时再补上。运营人员可以往名单里加，运营开通不受限
BUILTIN_RESERVED = frozenset(
    {"platform", "system", "admin", "default", "ops", "api", "www", "opscenter", "uc"}
)
#: 服务条款链接：同源路径或 http(s) 完整地址
_TERMS_URL_RE = re.compile(r"^(/(?![/\\])\S*|https?://\S+)$")


class CounterKind(StrEnum):
    #: 查企业代码：按分钟计
    CHECK_CODE = "CHECK_CODE"
    #: 提交注册：按小时计
    SUBMIT = "SUBMIT"


class SignupStatus(StrEnum):
    """注册的状态，按开通操作算。"""

    #: 开通中：企业还没建好（同步那一次没等到回答，后台在确认）
    OPENING = "OPENING"
    #: 可以进入：企业建好了，其余系统在准备
    READY = "READY"
    #: 已完成：各系统都建好了
    DONE = "DONE"
    #: 作废：确认用户中心没建成，请再提交一次
    VOID = "VOID"


@dataclass(frozen=True)
class SignupForm:
    """注册页提交的全部内容。密码只在这里，交给租户领域后就不再出现。"""

    company_name: str
    code: str
    admin_name: str
    account: str
    password: str = field(repr=False)
    accept_terms: bool = False


def _int(raw: Any, name: str, *, low: int, high: int) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or not low <= raw <= high:
        raise Invalid("VALIDATION_FAILED", f"{name} 要是 {low}–{high} 之间的整数", field=name)
    return raw


def _opt_int(raw: Any, name: str, *, low: int, high: int) -> int | None:
    """None = 不限。"""
    return None if raw is None else _int(raw, name, low=low, high=high)


@dataclass(frozen=True)
class SignupLimits:
    """限频和封顶的数字。"""

    checks_per_ip_minute: int = 20
    submits_per_ip_hour: int = 3
    signups_per_day: int = 50

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> SignupLimits:
        d = cls()

        def get(name: str, low: int, high: int) -> int:
            return _int(raw.get(name, getattr(d, name)), name, low=low, high=high)

        return cls(
            checks_per_ip_minute=get("checks_per_ip_minute", 1, 10_000),
            submits_per_ip_hour=get("submits_per_ip_hour", 1, 10_000),
            # 0 = 开着入口、但一个也不放（临时止住）
            signups_per_day=get("signups_per_day", 0, 100_000),
        )

    def dump(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SignupPlan:
    """新企业的标准配置。改了只影响以后的注册。"""

    #: 开通哪些应用（应用编码）
    apps: tuple[str, ...] = ("atlas",)
    #: 开通的应用全员可用
    apps_for_everyone: bool = True
    #: 人员名额；None = 不限
    max_users: int | None = 5
    #: 有效期（天）；None = 不到期
    valid_days: int | None = 30
    #: 各系统的份额 {系统编码: 份额}；没给的系统用它的默认份额
    quotas: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: 初始化开关 {系统编码: {初始化项: 开 / 关}}：只存运营人员改过默认的项，以后新加的项按它的默认
    setup: Selection = field(default_factory=dict)

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> SignupPlan:
        d = cls()
        apps = raw.get("apps", list(d.apps))
        if not isinstance(apps, list) or not all(isinstance(a, str) for a in apps):
            raise Invalid("VALIDATION_FAILED", "开通的应用要是应用编码的列表", field="apps")
        quotas = raw.get("quotas") or {}
        if not isinstance(quotas, dict) or not all(isinstance(q, dict) for q in quotas.values()):
            raise Invalid("VALIDATION_FAILED", "份额要按系统编码给", field="quotas")
        for q in quotas.values():
            for k, v in q.items():
                if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 0):
                    raise Invalid("VALIDATION_FAILED", f"份额 {k} 要是非负整数或不填", field=k)
        return cls(
            apps=tuple(dict.fromkeys(a.strip() for a in apps if a.strip())),
            apps_for_everyone=bool(raw.get("apps_for_everyone", d.apps_for_everyone)),
            max_users=_opt_int(raw.get("max_users", d.max_users), "max_users", low=1, high=100_000),
            valid_days=_opt_int(
                raw.get("valid_days", d.valid_days), "valid_days", low=1, high=3650
            ),
            quotas={str(k): dict(v) for k, v in quotas.items()},
            setup=_plan_setup(raw),
        )

    def dump(self) -> dict[str, Any]:
        out = asdict(self)
        out["apps"] = list(self.apps)
        return out

    def open_request(self, form: SignupForm, now: datetime) -> OpenRequest:
        """企业和首个管理员来自表单，其余全部来自方案；到期时间 = 现在 + 有效期。"""
        return OpenRequest(
            code=form.code,
            name=form.company_name,
            admin={"account": form.account, "name": form.admin_name},
            max_users=self.max_users,
            expires_at=now + timedelta(days=self.valid_days) if self.valid_days else None,
            apps=list(self.apps),
            quotas={k: dict(v) for k, v in self.quotas.items()},
            setup={k: dict(v) for k, v in self.setup.items()},
            apps_for_everyone=self.apps_for_everyone,
            initiator=Initiator.SIGNUP,
            admin_password=form.password,
        )


def _plan_setup(raw: dict[str, Any]) -> Selection:
    """注册方案里的初始化开关。旧写法转成现在的「Atlas · 技能」（SKILLS_ITEM）：

    · 更早的方案只有「装不装默认技能」（install_default_skills）：关着的转成关（开着的就是默认值）
    · 技能应用原来的初始化项 default_skills（12-09 退役，新企业的技能改由 Atlas 按配置装）
    """
    setup = parse_selection(raw.get("setup"))
    system, item = SKILLS_ITEM
    if raw.get("install_default_skills") is False and "setup" not in raw:
        setup.setdefault(system, {})[item] = False
    old_system, old_item = LEGACY_SKILLS_ITEM
    legacy = setup.get(old_system, {}).pop(old_item, None)
    if legacy is not None:
        setup.setdefault(system, {}).setdefault(item, legacy)
    if old_system in setup and not setup[old_system]:
        del setup[old_system]
    return setup


@dataclass(frozen=True)
class CodePolicy:
    """企业代码在本地先查两样：格式和保留名单。有没有被占用要问用户中心。"""

    reserved: frozenset[str]

    def check(self, code: str) -> str | None:
        """→ 不能用的原因；None = 本地这两关过了。"""
        if not CODE_RE.match(code):
            return CODE_RULE
        if code in self.reserved:
            return "这个企业代码是保留的，换一个"
        return None


def _floor(now: datetime, window: timedelta) -> datetime:
    step = int(window.total_seconds())
    return datetime.fromtimestamp(int(now.timestamp()) // step * step, UTC)


class SignupGate:
    """按来源 IP 限频、按全平台每天封顶。"""

    def __init__(self, session: AsyncSession, tz: ZoneInfo) -> None:
        self.session = session
        self.tz = tz

    async def hit(self, ip: str, kind: CounterKind, limit: int, window: timedelta) -> None:
        """这个 IP 这个时间窗计一次；超了就拒绝，告诉注册页多久以后再来。

        ★ 计数单独提交：后面开通被拒绝、整个请求回滚，这一次照样算上。
        """
        now = utcnow()
        start = _floor(now, window)
        table = SignupCounter.__table__
        stmt = (
            insert(table)
            .values(ip=ip, kind=kind.value, window_start=start, hits=1)
            .on_conflict_do_update(
                constraint="uk_ops_signup_counter_window", set_={"hits": table.c.hits + 1}
            )
            .returning(table.c.hits)
        )
        hits = int((await self.session.execute(stmt)).scalar_one())
        await self.session.commit()
        if hits > limit:
            retry_after = int((start + window - now).total_seconds()) + 1
            raise TooMany(
                "SIGNUP_TOO_FREQUENT",
                f"操作太频繁，请 {_wait_text(retry_after)}后再试",
                retry_after=retry_after,
            )

    async def used_today(self) -> int:
        """今天（按 tz 的自然日）已经注册了几个。"""
        local = utcnow().astimezone(self.tz)
        start = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
        n = await self.session.scalar(
            select(func.count()).select_from(SignupRecord).where(SignupRecord.created_at >= start)
        )
        return int(n or 0)


def _wait_text(seconds: int) -> str:
    return f"{seconds} 秒" if seconds < 60 else f"{(seconds + 59) // 60} 分钟"


def _digest(receipt: str) -> str:
    return hashlib.sha256(receipt.encode()).hexdigest()


def _rejected(exc: OpsError) -> OpsError:
    """用户中心拒绝建企业：把它的原话转给注册页，能对上表单的字段就标出来。"""
    upstream = exc.details.get("upstream_code") or "SIGNUP_REJECTED"
    reason = exc.details.get("reason") or "注册没有成功，请检查填写的内容"
    up_field = exc.details.get("field")
    if upstream == "TENANT_CODE_EXISTS":
        return Conflict(upstream, "企业代码已被占用，换一个", field="code")
    if upstream == "PASSWORD_POLICY":
        return Invalid(upstream, reason, field="password")
    form_field = {"code": "code", "account": "account"}.get(up_field or "")
    if form_field is None and up_field == "name":
        form_field = "admin_name"
    return Invalid(upstream, reason, field=form_field)


class SignupService:
    def __init__(self, session: AsyncSession, client: OpsClient, *, tz: ZoneInfo) -> None:
        self.session = session
        self.client = client
        self.tenants = TenantOps(session, client)
        self.gate = SignupGate(session, tz)

    # ── 注册设置

    async def _row(self, *, lock: bool = False) -> SignupSettingsRow:
        stmt = select(SignupSettingsRow).order_by(SignupSettingsRow.id).limit(1)
        if lock:
            stmt = stmt.with_for_update()
        row = await self.session.scalar(stmt)
        if row is None:
            # 迁移时建好的；万一被删了，按默认补一行（入口关着）
            row = SignupSettingsRow(
                enabled=False,
                plan=SignupPlan().dump(),
                limits=SignupLimits().dump(),
                reserved_codes=[],
                version=1,
            )
            self.session.add(row)
            await self.session.flush()
        return row

    def _builtin_reserved(self) -> frozenset[str]:
        return BUILTIN_RESERVED | {e.code for e in self.client.registry.all()}

    def _policy(self, row: SignupSettingsRow) -> CodePolicy:
        return CodePolicy(self._builtin_reserved() | set(row.reserved_codes or []))

    @staticmethod
    def _ensure_open(row: SignupSettingsRow) -> None:
        if not row.enabled:
            raise Forbidden("SIGNUP_CLOSED", "暂未开放注册新企业")

    # ── 注册页（不用登录）

    async def status(self) -> dict[str, Any]:
        """是否开放；开着时一并给出服务条款链接。"""
        row = await self._row()
        return {"enabled": row.enabled, "terms_url": row.terms_url if row.enabled else None}

    async def check_code(self, code: str, ip: str) -> dict[str, Any]:
        """企业代码能不能用：同一 IP 每分钟限频；本地查格式和保留名单，再问用户中心有没有被占用。"""
        row = await self._row()
        self._ensure_open(row)
        limits = SignupLimits.parse(row.limits)
        await self.gate.hit(
            ip, CounterKind.CHECK_CODE, limits.checks_per_ip_minute, timedelta(minutes=1)
        )
        code = (code or "").strip().lower()
        why = self._policy(row).check(code)
        if why is None and await self.tenants.code_taken(code, SIGNUP_WHO):
            why = "企业代码已被占用，换一个"
        return {"code": code, "available": why is None, "reason": why}

    async def register(self, form: SignupForm, ip: str) -> dict[str, Any]:
        """依次过开关、表单、IP 每小时限频、每天封顶、企业代码；再按注册方案开通、记注册记录。"""
        row = await self._row()
        self._ensure_open(row)
        form = _clean(form, terms_required=bool(row.terms_url))
        limits = SignupLimits.parse(row.limits)
        await self.gate.hit(ip, CounterKind.SUBMIT, limits.submits_per_ip_hour, timedelta(hours=1))
        if await self.gate.used_today() >= limits.signups_per_day:
            raise TooMany("SIGNUP_DAILY_FULL", "今天的注册名额已满，请明天再来")
        why = self._policy(row).check(form.code)
        if why is not None:
            raise Invalid("CODE_UNAVAILABLE", why, field="code")

        req = SignupPlan.parse(row.plan).open_request(form, utcnow())
        try:
            out = await self.tenants.open(req, SIGNUP_WHO)
        except OpsError as exc:
            if exc.code == "TENANT_REJECTED":
                # 什么都不留下（请求回滚）；计数已经单独提交
                raise _rejected(exc) from exc
            raise
        op = out["operation"]
        receipt = "rcp_" + secrets.token_urlsafe(24)
        self.session.add(
            SignupRecord(
                signup_uuid=uuid4(),
                tenant_uuid=UUID(op["tenant_id"]),
                tenant_code=form.code,
                tenant_name=form.company_name,
                admin_account=form.account,
                operation_uuid=UUID(op["id"]),
                ip=ip,
                receipt_hash=_digest(receipt),
            )
        )
        if out["tenant"] is None:
            status = SignupStatus.OPENING
        else:
            status = SignupStatus.DONE if op["status"] == "DONE" else SignupStatus.READY
        logger.info("自助注册：企业 %s（%s），来自 %s", form.code, status, ip)
        return {
            "status": status,
            "tenant_code": form.code,
            "tenant_name": form.company_name,
            "account": form.account,
            # ★ 原文只在这一次响应里：库里只存摘要
            "receipt": receipt,
        }

    async def result(self, receipt: str) -> dict[str, Any]:
        """凭回执查结果（第一步没等到用户中心回答时用）：不含任何密码。"""
        rec = await self.session.scalar(
            select(SignupRecord).where(SignupRecord.receipt_hash == _digest(receipt or ""))
        )
        if rec is None:
            raise NotFound("SIGNUP_NOT_FOUND", "没有这次注册")
        status = (await self._statuses([rec.operation_uuid]))[rec.operation_uuid]
        return {"status": status, "tenant_code": rec.tenant_code}

    async def _statuses(self, op_uuids: list[UUID]) -> dict[UUID, SignupStatus]:
        """按开通操作算：作废 → VOID；全做完 → DONE；第一步（建企业）做完 → READY；否则 OPENING。"""
        if not op_uuids:
            return {}
        ops = {
            o.operation_uuid: o
            for o in await self.session.scalars(
                select(TenantOperation).where(TenantOperation.operation_uuid.in_(op_uuids))
            )
        }
        first = {
            s.operation_uuid: s
            for s in await self.session.scalars(
                select(OperationStep).where(
                    OperationStep.operation_uuid.in_(op_uuids), OperationStep.seq == 1
                )
            )
        }
        out: dict[UUID, SignupStatus] = {}
        for u in op_uuids:
            op, step = ops.get(u), first.get(u)
            if op is None or op.status == "VOID":
                out[u] = SignupStatus.VOID
            elif op.status == "DONE":
                out[u] = SignupStatus.DONE
            elif step is not None and step.status == "DONE":
                out[u] = SignupStatus.READY
            else:
                out[u] = SignupStatus.OPENING
        return out

    # ── 运营人员（租户模块）

    async def settings(self) -> dict[str, Any]:
        return self._settings_view(await self._row())

    def _settings_view(self, row: SignupSettingsRow) -> dict[str, Any]:
        return {
            "enabled": row.enabled,
            "plan": SignupPlan.parse(row.plan).dump(),
            "limits": SignupLimits.parse(row.limits).dump(),
            "reserved_codes": list(row.reserved_codes or []),
            #: 内置的保留代码（代码里写的 + 各系统的编码），只读
            "builtin_reserved_codes": sorted(self._builtin_reserved()),
            "terms_url": row.terms_url,
            "version": row.version,
            "updated_by": row.updated_by_name,
            "updated_at": row.updated_at.isoformat(),
        }

    async def update_settings(
        self, changes: dict[str, Any], version: int, by: Who
    ) -> dict[str, Any]:
        """改注册设置。按版本号：两个人同时改，后保存的被拒、要先看到别人的改动。只影响以后的注册。"""
        row = await self._row(lock=True)
        if row.version != version:
            raise Conflict("VERSION_CONFLICT", "注册设置已经被别人改过，刷新后再改")
        diff: dict[str, Any] = {}
        if "enabled" in changes and bool(changes["enabled"]) != row.enabled:
            row.enabled = bool(changes["enabled"])
            diff["enabled"] = row.enabled
        if "plan" in changes:
            plan = SignupPlan.parse(changes["plan"] or {})
            await self._check_plan(plan, by)
            if plan.dump() != SignupPlan.parse(row.plan).dump():
                row.plan = plan.dump()
                diff["plan"] = row.plan
        if "limits" in changes:
            limits = SignupLimits.parse(changes["limits"] or {}).dump()
            if limits != SignupLimits.parse(row.limits).dump():
                row.limits = limits
                diff["limits"] = limits
        if "reserved_codes" in changes:
            codes = _reserved(changes["reserved_codes"])
            if codes != list(row.reserved_codes or []):
                row.reserved_codes = codes
                diff["reserved_codes"] = codes
        if "terms_url" in changes:
            url = (changes["terms_url"] or "").strip() or None
            if url is not None and (len(url) > 512 or not _TERMS_URL_RE.match(url)):
                raise Invalid(
                    "VALIDATION_FAILED",
                    "服务条款链接要是 http(s) 地址或 / 开头的路径",
                    field="terms_url",
                )
            if url != row.terms_url:
                row.terms_url = url
                diff["terms_url"] = url
        if diff:
            row.version += 1
            row.updated_by = by.operator_uuid
            row.updated_by_name = (by.name or "")[:32] or None
            row.updated_at = utcnow()
            record(
                self.session,
                by,
                "signup.settings",
                module=TENANT_MODULE,
                target="自助注册",
                detail=diff,
                result="OK",
            )
            await self.session.flush()
        return self._settings_view(row)

    async def _check_plan(self, plan: SignupPlan, by: Who) -> None:
        """方案里的应用、份额、初始化开关要对得上：不然每一次注册都会被拒绝。"""
        registry = self.client.registry
        await SetupCatalog(self.client).check(plan.setup, complete=False)
        for code in plan.quotas:
            entry = registry.get(code)
            if entry is None or not entry.has(Capability.CAPACITY):
                raise Invalid("VALIDATION_FAILED", f"系统 {code} 没有份额", field="quotas")
        if not plan.apps:
            return
        apps = await self.client.call(
            registry.user_center.code, "GET", "/apps", stamp=stamp_of(by.operator_uuid, by.name)
        )
        usable = {
            a["code"]
            for a in apps or []
            if a.get("code")
            and not a.get("is_builtin")
            and not a.get("system_only")
            and a.get("status") == "active"
        }
        missing = [a for a in plan.apps if a not in usable]
        if missing:
            raise Invalid(
                "VALIDATION_FAILED",
                f"应用 {'、'.join(missing)} 不存在、已停用或只能开给系统租户",
                field="apps",
            )

    async def records(
        self, *, ip: str | None = None, before: datetime | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """注册记录：时间、企业、首个管理员账号、来源 IP、状态。按时间倒序，before 翻页。"""
        stmt = select(SignupRecord).order_by(SignupRecord.created_at.desc(), SignupRecord.id.desc())
        if ip:
            stmt = stmt.where(SignupRecord.ip == ip.strip())
        if before:
            stmt = stmt.where(SignupRecord.created_at < before)
        rows = list(await self.session.scalars(stmt.limit(max(1, min(limit, 200)))))
        statuses = await self._statuses([r.operation_uuid for r in rows])
        return [
            {
                "id": str(r.signup_uuid),
                "created_at": r.created_at.isoformat(),
                "tenant_id": str(r.tenant_uuid),
                "tenant_code": r.tenant_code,
                "tenant_name": r.tenant_name,
                "admin_account": r.admin_account,
                "ip": r.ip,
                "operation_id": str(r.operation_uuid),
                "status": statuses[r.operation_uuid],
            }
            for r in rows
        ]


def _clean(form: SignupForm, *, terms_required: bool) -> SignupForm:
    """表单的基本检查；账号格式、密码规则由用户中心按它自己的规则查。"""
    name = form.company_name.strip()
    if not name or len(name) > 64:
        raise Invalid("VALIDATION_FAILED", "请填写企业名称（最多 64 个字）", field="company_name")
    admin_name = form.admin_name.strip()
    if not admin_name or len(admin_name) > 32:
        raise Invalid("VALIDATION_FAILED", "请填写你的姓名（最多 32 个字）", field="admin_name")
    if terms_required and not form.accept_terms:
        raise Invalid("TERMS_NOT_ACCEPTED", "请先阅读并同意服务条款", field="accept_terms")
    return SignupForm(
        company_name=name,
        code=form.code.strip().lower(),
        admin_name=admin_name,
        account=form.account.strip(),
        password=form.password,
        accept_terms=form.accept_terms,
    )


def _reserved(raw: Any) -> list[str]:
    if not isinstance(raw, list) or not all(isinstance(c, str) for c in raw):
        raise Invalid("VALIDATION_FAILED", "保留的企业代码要是列表", field="reserved_codes")
    codes = list(dict.fromkeys(c.strip().lower() for c in raw if c.strip()))
    bad = [c for c in codes if not CODE_RE.match(c)]
    if bad:
        raise Invalid(
            "VALIDATION_FAILED", f"{'、'.join(bad)} 不是合法的企业代码", field="reserved_codes"
        )
    return codes


class SignupCounterSweep(Job):
    """删掉一天以前的限频计数（每个实例都跑，删重了也没事）。"""

    type = "opscenter.signup_counter_sweep"
    description = "清理自助注册的限频计数"

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self.tick()

    async def tick(self) -> int:
        async with self._sessions() as s:
            result = await s.execute(
                delete(SignupCounter).where(
                    SignupCounter.window_start < utcnow() - timedelta(days=1)
                )
            )
            await s.commit()
        return int(getattr(result, "rowcount", 0) or 0)
