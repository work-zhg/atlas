from __future__ import annotations

import hashlib
import logging
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, TypedDict
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .access import TENANT_MODULE
from .audit import AuditLog, Who
from .db.models import SignupRecord, SignupSettingsRow, StepStatus
from .errors import Conflict, Forbidden, Invalid, NotFound, OpsError, TooMany
from .gateway import Capability, OpsClient, stamp_of
from .gateway_api import OpsGateway
from .operation_repository import OperationRepository
from .setup import LEGACY_SKILLS_ITEM, SKILLS_ITEM, Quota, Selection, SetupCatalog, parse_selection
from .signup_repository import SignupRepository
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

SIGNUP_WHO = Who(None, "自助注册")

CODE_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
CODE_RULE = "企业代码：小写字母开头，可以用小写字母、数字和 -，2–32 位"
BUILTIN_RESERVED = frozenset(
    {"platform", "system", "admin", "default", "ops", "api", "www", "opscenter", "uc", "demo"}
)
_TERMS_URL_RE = re.compile(r"^(/(?![/\\])\S*|https?://\S+)$")


class CounterKind(StrEnum):
    CHECK_CODE = "CHECK_CODE"
    SUBMIT = "SUBMIT"


class SignupStatus(StrEnum):
    """注册的状态，按开通操作算。"""

    OPENING = "OPENING"
    READY = "READY"
    DONE = "DONE"
    VOID = "VOID"


@dataclass(frozen=True)
class SignupForm:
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
    return None if raw is None else _int(raw, name, low=low, high=high)


class SignupLimitsOut(TypedDict):
    checks_per_ip_minute: int
    submits_per_ip_hour: int
    signups_per_day: int


class SignupPlanOut(TypedDict):
    apps: list[str]
    max_users: int | None
    valid_days: int | None
    quotas: dict[str, Quota]
    setup: Selection


@dataclass(frozen=True)
class SignupLimits:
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
            signups_per_day=get("signups_per_day", 0, 100_000),
        )

    def dump(self) -> SignupLimitsOut:
        return {
            "checks_per_ip_minute": self.checks_per_ip_minute,
            "submits_per_ip_hour": self.submits_per_ip_hour,
            "signups_per_day": self.signups_per_day,
        }


@dataclass(frozen=True)
class SignupPlan:
    apps: tuple[str, ...] = ("atlas",)
    max_users: int | None = 5
    valid_days: int | None = 30
    quotas: dict[str, Quota] = field(default_factory=dict)
    setup: Selection = field(default_factory=dict)

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> SignupPlan:
        d = cls()
        apps = raw.get("apps", list(d.apps))
        if not isinstance(apps, list) or not all(isinstance(a, str) for a in apps):
            raise Invalid("VALIDATION_FAILED", "开通的应用要是应用编码的列表", field="apps")
        quotas = raw.get("quotas") or {}
        if not isinstance(quotas, dict) or not all(isinstance(q, dict) for q in quotas.values()):
            raise Invalid("VALIDATION_FAILED", "配额必须按系统编码设置", field="quotas")
        for q in quotas.values():
            for k, v in q.items():
                if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 0):
                    raise Invalid("VALIDATION_FAILED", f"配额 {k} 必须为非负整数或留空", field=k)
        return cls(
            apps=tuple(dict.fromkeys(a.strip() for a in apps if a.strip())),
            max_users=_opt_int(raw.get("max_users", d.max_users), "max_users", low=1, high=100_000),
            valid_days=_opt_int(
                raw.get("valid_days", d.valid_days), "valid_days", low=1, high=3650
            ),
            quotas={str(k): dict(v) for k, v in quotas.items()},
            setup=_plan_setup(raw),
        )

    def dump(self) -> SignupPlanOut:
        return {
            "apps": list(self.apps),
            "max_users": self.max_users,
            "valid_days": self.valid_days,
            "quotas": self.quotas,
            "setup": self.setup,
        }

    def open_request(self, form: SignupForm, now: datetime) -> OpenRequest:
        return OpenRequest(
            code=form.code,
            name=form.company_name,
            admin={"account": form.account, "name": form.admin_name},
            max_users=self.max_users,
            expires_at=now + timedelta(days=self.valid_days) if self.valid_days else None,
            apps=list(self.apps),
            quotas={k: dict(v) for k, v in self.quotas.items()},
            setup={k: dict(v) for k, v in self.setup.items()},
            initiator=Initiator.SIGNUP,
            admin_password=form.password,
        )


def _plan_setup(raw: dict[str, Any]) -> Selection:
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
    reserved: frozenset[str]

    def check(self, code: str) -> str | None:
        if not CODE_RE.match(code):
            return CODE_RULE
        if code in self.reserved:
            return "这个企业代码是保留的，换一个"
        return None


def _floor(now: datetime, window: timedelta) -> datetime:
    step = int(window.total_seconds())
    return datetime.fromtimestamp(int(now.timestamp()) // step * step, UTC)


class SignupGate:
    def __init__(self, repo: SignupRepository, tz: ZoneInfo) -> None:
        self.repo = repo
        self.tz = tz

    async def hit(self, ip: str, kind: CounterKind, limit: int, window: timedelta) -> None:
        now = utcnow()
        start = _floor(now, window)
        hits = await self.repo.bump(ip, kind.value, start)
        if hits > limit:
            retry_after = int((start + window - now).total_seconds()) + 1
            raise TooMany(
                "SIGNUP_TOO_FREQUENT",
                f"操作太频繁，请 {_wait_text(retry_after)}后再试",
                retry_after=retry_after,
            )

    async def used_today(self) -> int:
        local = utcnow().astimezone(self.tz)
        start = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
        return await self.repo.count_since(start)


def _wait_text(seconds: int) -> str:
    return f"{seconds} 秒" if seconds < 60 else f"{(seconds + 59) // 60} 分钟"


def _digest(receipt: str) -> str:
    return hashlib.sha256(receipt.encode()).hexdigest()


def _rejected(exc: OpsError) -> OpsError:
    upstream = exc.details.get("upstream_code")
    reason = exc.details.get("reason") or "注册没有成功，请检查填写的内容"
    up_field = exc.details.get("field")
    if upstream == "TENANT_CODE_EXISTS":
        return Conflict("TENANT_CODE_EXISTS", "企业代码已被占用，换一个", field="code")
    if upstream == "PASSWORD_POLICY":
        return Invalid("PASSWORD_POLICY", reason, field="password")
    form_field = {"code": "code", "account": "account"}.get(up_field or "")
    if form_field is None and up_field == "name":
        form_field = "admin_name"
    return Invalid("SIGNUP_REJECTED", reason, field=form_field, upstream_code=upstream)


class SignupStatusOut(TypedDict):
    enabled: bool
    terms_url: str | None


class CodeCheckOut(TypedDict):
    code: str
    available: bool
    reason: str | None


class SignedUpOut(TypedDict):
    status: SignupStatus
    tenant_code: str
    tenant_name: str
    account: str
    receipt: str


class SignupResultOut(TypedDict):
    status: SignupStatus
    tenant_code: str


class SignupSettingsOut(TypedDict):
    enabled: bool
    plan: SignupPlanOut
    limits: SignupLimitsOut
    reserved_codes: list[str]
    builtin_reserved_codes: list[str]
    terms_url: str | None
    version: int
    updated_by: str | None
    updated_at: str


class SignupRecordOut(TypedDict):
    id: str
    created_at: str
    tenant_id: str
    tenant_code: str
    tenant_name: str
    admin_account: str
    ip: str
    operation_id: str
    status: SignupStatus


class SignupService:
    def __init__(self, session: AsyncSession, client: OpsClient, *, tz: ZoneInfo) -> None:
        self.session = session
        self.client = client
        self.tenants = TenantOps(session, client)
        self.repo = SignupRepository(session)
        self.operations = OperationRepository(session)
        self.gate = SignupGate(self.repo, tz)

    async def _row(self, *, lock: bool = False) -> SignupSettingsRow:
        row = await self.repo.settings(lock=lock)
        if row is None:
            row = SignupSettingsRow(
                enabled=False,
                plan=SignupPlan().dump(),
                limits=SignupLimits().dump(),
                reserved_codes=[],
                version=1,
            )
            await self.repo.save_settings(row)
        return row

    def _builtin_reserved(self) -> frozenset[str]:
        return BUILTIN_RESERVED | {e.code for e in self.client.registry.all()}

    def _policy(self, row: SignupSettingsRow) -> CodePolicy:
        return CodePolicy(self._builtin_reserved() | set(row.reserved_codes or []))

    @staticmethod
    def _ensure_open(row: SignupSettingsRow) -> None:
        if not row.enabled:
            raise Forbidden("SIGNUP_CLOSED", "暂未开放注册新企业")

    async def status(self) -> SignupStatusOut:
        row = await self._row()
        return {"enabled": row.enabled, "terms_url": row.terms_url if row.enabled else None}

    async def check_code(self, code: str, ip: str) -> CodeCheckOut:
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

    async def register(self, form: SignupForm, ip: str) -> SignedUpOut:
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
                raise _rejected(exc) from exc
            raise
        op = out["operation"]
        receipt = "rcp_" + secrets.token_urlsafe(24)
        self.repo.add(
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
            "receipt": receipt,
        }

    async def result(self, receipt: str) -> SignupResultOut:
        rec = await self.repo.by_receipt(_digest(receipt or ""))
        if rec is None:
            raise NotFound("SIGNUP_NOT_FOUND", "没有这次注册")
        status = (await self._statuses([rec.operation_uuid]))[rec.operation_uuid]
        return {"status": status, "tenant_code": rec.tenant_code}

    async def _statuses(self, op_uuids: list[UUID]) -> dict[UUID, SignupStatus]:
        if not op_uuids:
            return {}
        ops = await self.operations.many(op_uuids)
        first = await self.operations.steps_of(op_uuids, seq=1)
        out: dict[UUID, SignupStatus] = {}
        for u in op_uuids:
            op, step = ops.get(u), next(iter(first[u]), None)
            if op is None or op.status == "VOID":
                out[u] = SignupStatus.VOID
            elif op.status == "DONE":
                out[u] = SignupStatus.DONE
            elif step is not None and step.status == StepStatus.DONE:
                out[u] = SignupStatus.READY
            else:
                out[u] = SignupStatus.OPENING
        return out

    async def settings(self) -> SignupSettingsOut:
        return self._settings_view(await self._row())

    def _settings_view(self, row: SignupSettingsRow) -> SignupSettingsOut:
        return {
            "enabled": row.enabled,
            "plan": SignupPlan.parse(row.plan).dump(),
            "limits": SignupLimits.parse(row.limits).dump(),
            "reserved_codes": list(row.reserved_codes or []),
            "builtin_reserved_codes": sorted(self._builtin_reserved()),
            "terms_url": row.terms_url,
            "version": row.version,
            "updated_by": row.updated_by_name,
            "updated_at": row.updated_at.isoformat(),
        }

    async def update_settings(
        self, changes: dict[str, Any], version: int, by: Who
    ) -> SignupSettingsOut:
        row = await self._row(lock=True)
        if row.version != version:
            raise Conflict("VERSION_CONFLICT", "注册设置已被他人修改，请刷新后重试")
        diff: dict[str, Any] = {}
        if "enabled" in changes and bool(changes["enabled"]) != row.enabled:
            row.enabled = bool(changes["enabled"])
            diff["enabled"] = row.enabled
        if "plan" in changes:
            plan = SignupPlan.parse(changes["plan"] or {})
            await self._check_plan(plan, by)
            if plan.dump() != SignupPlan.parse(row.plan).dump():
                row.plan = dict(plan.dump())
                diff["plan"] = row.plan
        if "limits" in changes:
            limits = SignupLimits.parse(changes["limits"] or {}).dump()
            if limits != SignupLimits.parse(row.limits).dump():
                row.limits = dict(limits)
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
            AuditLog.record(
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
        registry = self.client.registry
        await SetupCatalog(self.client).check(plan.setup, complete=False)
        for code in plan.quotas:
            entry = registry.get(code)
            if entry is None or not entry.has(Capability.CAPACITY):
                raise Invalid("VALIDATION_FAILED", f"系统 {code} 不支持配额", field="quotas")
        if not plan.apps:
            return
        stamp = stamp_of(by.operator_uuid, by.name)
        apps = await OpsGateway(self.client).user_center(stamp).apps()
        usable = {
            a["code"]
            for a in apps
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
    ) -> list[SignupRecordOut]:
        rows = await self.repo.list(ip=ip, before=before, limit=max(1, min(limit, 200)))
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
    type = "opscenter.signup_counter_sweep"
    description = "清理自助注册的限频计数"

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self.tick()

    async def tick(self) -> int:
        async with self._sessions() as s:
            return await SignupRepository(s).drop_counters(utcnow() - timedelta(days=1))
