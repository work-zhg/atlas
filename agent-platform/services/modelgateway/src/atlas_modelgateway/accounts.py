from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from atlas_base import clipped, joined, said
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import AuditLog
from .db.models import GwAccount, GwModel, GwRoute
from .errors import Conflict, Invalid, NotFound
from .i18n import t
from .kms import ModelSecrets
from .notify import ConfigNotifier
from .provider import Op, ProviderCatalog
from .shared.health import IssueRecord, RouteHealth
from .shared.kernel import (
    AccountRef,
    Egress,
    Format,
    Interface,
    ModelCaps,
    PlainSecret,
    SecretUnavailable,
)
from .shared.upstream import AddressGuard, UpstreamClient, UpstreamError

__all__ = ["AccountInput", "AccountService", "AccountStatus", "ProbeResult", "account_fields"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AccountInput:
    name: str
    provider: str
    endpoints: dict[str, str]
    secret: str | None
    egress: str = "direct"
    first_content_timeout_s: int | None = None
    balance_alert: Decimal | None = None
    remark: str = ""
    enabled: bool = True


type Health = Literal["ok", "cooling", "abnormal", "disabled"]


@dataclass(frozen=True)
class AccountStatus:
    state: Health
    issue: IssueRecord | None = None
    cooling: int = 0
    low_balance: bool = False


@dataclass
class ProbeStep:
    name: str
    ok: bool
    message: str = ""


@dataclass
class ProbeResult:
    ok: bool
    steps: list[ProbeStep] = field(default_factory=list)
    upstream_models: list[str] | None = None
    balance: Decimal | None = None

    @property
    def problem(self) -> str:
        return joined(
            t("probe.failure", kind=s.name, problem=s.message) for s in self.steps if not s.ok
        )


class AccountService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        secrets: ModelSecrets,
        catalog: ProviderCatalog,
        guard: AddressGuard,
        health: RouteHealth,
    ) -> None:
        self.session = session
        self.secrets = secrets
        self.catalog = catalog
        self.guard = guard
        self.health = health

    async def list(self) -> list[GwAccount]:
        return list(await self.session.scalars(select(GwAccount).order_by(GwAccount.created_at)))

    async def get(self, uuid: UUID) -> GwAccount:
        row = await self.session.scalar(select(GwAccount).where(GwAccount.uuid == uuid))
        if row is None:
            raise NotFound(t("account.notFound"))
        return row

    async def route_counts(self) -> dict[UUID, int]:
        rows = await self.session.execute(
            select(GwRoute.account_uuid, func.count()).group_by(GwRoute.account_uuid)
        )
        return {a: n for a, n in rows}

    async def status(self, rows: Sequence[GwAccount]) -> dict[UUID, AccountStatus]:
        ids = {a.uuid for a in rows}
        refs = [r for r in await self.session.scalars(select(GwRoute)) if r.account_uuid in ids]
        cooling, issues = await self.health.lookup([r.uuid for r in refs], list(ids))
        now = datetime.now(UTC).timestamp()
        out: dict[UUID, AccountStatus] = {}
        for a in rows:
            low = bool(
                a.balance_alert is not None
                and a.balance is not None
                and a.balance < a.balance_alert
            )
            n = sum(1 for r in refs if r.account_uuid == a.uuid and cooling.get(r.uuid, 0) > now)
            if not a.enabled:
                out[a.uuid] = AccountStatus("disabled", low_balance=low)
            elif a.uuid in issues:
                out[a.uuid] = AccountStatus("abnormal", issues[a.uuid], n, low)
            elif n:
                out[a.uuid] = AccountStatus("cooling", cooling=n, low_balance=low)
            else:
                out[a.uuid] = AccountStatus("ok", low_balance=low)
        return out

    def ref(self, row: GwAccount, *, secret: str | None = None) -> AccountRef:
        known = {f.value for f in Format}
        return AccountRef(
            uuid=row.uuid,
            provider=row.provider,
            endpoints={Format(k): v for k, v in (row.endpoints or {}).items() if v and k in known},
            secret=PlainSecret(secret) if secret is not None else self.secrets.account(row),
            egress=Egress(row.egress),
            first_content_timeout_s=float(row.first_content_timeout_s)
            if row.first_content_timeout_s
            else None,
            enabled=row.enabled,
        )

    def _validate(self, data: AccountInput, *, creating: bool) -> dict[str, str]:
        if not data.name.strip():
            raise Invalid(t("account.nameRequired"))
        if not self.catalog.known(data.provider):
            raise Invalid(t("account.unknownVendor", provider=data.provider))
        spec = self.catalog.spec(data.provider)
        if data.egress not in ("direct", "proxy"):
            raise Invalid(t("account.badEgress"))
        endpoints = {k: v.strip() for k, v in data.endpoints.items() if v and v.strip()}
        if not endpoints:
            raise Invalid(t("account.endpointRequired"))
        for fmt, url in endpoints.items():
            if fmt not in {f.value for f in spec.formats}:
                raise Invalid(
                    t(
                        "account.noFormat",
                        provider=spec.display_name,
                        format=str(fmt),
                    )
                )
            parts = urlsplit(url.replace("{model}", "m"))
            if parts.scheme not in ("http", "https") or not parts.hostname:
                raise Invalid(t("account.badAddress", url=url))
            reason = self.guard.validate_static(url.replace("{model}", "m"))
            if reason:
                raise Invalid(t("account.addressRefused", url=url, reason=reason))
        if creating and not data.secret and not spec.key_optional:
            raise Invalid(t("account.secretRequired"))
        return endpoints

    async def create(self, data: AccountInput, *, actor: str) -> GwAccount:
        endpoints = self._validate(data, creating=True)
        await self._ensure_name_free(data.name.strip())
        row = GwAccount(
            name=data.name.strip()[:100],
            provider=data.provider,
            endpoints=endpoints,
            egress=data.egress,
            first_content_timeout_s=data.first_content_timeout_s,
            balance_alert=data.balance_alert,
            remark=data.remark,
            enabled=data.enabled,
            created_by=actor,
            updated_by=actor,
        )
        await self._set_secret(row, data.secret or "")
        self.session.add(row)
        await self._save(row)
        AuditLog.record(
            self.session,
            actor=actor,
            action="account.create",
            target=f"account:{row.uuid}",
            name=row.name,
        )
        ConfigNotifier.mark(self.session, tenant=row.tenant_uuid, tenant_changed=True)
        return row

    async def update(self, row: GwAccount, data: AccountInput, *, actor: str) -> GwAccount:
        if data.provider != row.provider:
            raise Invalid(t("account.vendorFixed"))
        endpoints = self._validate(data, creating=False)
        if data.name.strip() != row.name:
            await self._ensure_name_free(data.name.strip())
        row.name = data.name.strip()[:100]
        row.endpoints = endpoints
        row.egress = data.egress
        row.first_content_timeout_s = data.first_content_timeout_s
        row.balance_alert = data.balance_alert
        row.remark = data.remark
        row.enabled = data.enabled
        row.updated_by = actor
        if data.secret is not None:
            await self._set_secret(row, data.secret)
        await self._save(row)
        AuditLog.record(
            self.session,
            actor=actor,
            action="account.update",
            target=f"account:{row.uuid}",
            secret_changed=data.secret is not None,
        )
        ConfigNotifier.mark(self.session, tenant=row.tenant_uuid, tenant_changed=True)
        return row

    async def set_enabled(self, row: GwAccount, enabled: bool, *, actor: str) -> None:
        row.enabled = enabled
        row.updated_by = actor
        AuditLog.record(
            self.session,
            actor=actor,
            action="account.enable" if enabled else "account.disable",
            target=f"account:{row.uuid}",
        )
        ConfigNotifier.mark(self.session, tenant=row.tenant_uuid, tenant_changed=True)

    async def delete(self, row: GwAccount, *, actor: str) -> None:
        used = await self.session.scalar(
            select(func.count()).select_from(GwRoute).where(GwRoute.account_uuid == row.uuid)
        )
        if used:
            raise Conflict(
                t(
                    "account.inUse",
                    count=used,
                    name=row.name,
                )
            )
        tenant_uuid = row.tenant_uuid
        AuditLog.record(
            self.session,
            actor=actor,
            action="account.delete",
            target=f"account:{row.uuid}",
            name=row.name,
        )
        await self.session.delete(row)
        await self.session.flush()
        ConfigNotifier.mark(self.session, tenant=tenant_uuid, tenant_changed=True)

    async def _set_secret(self, row: GwAccount, secret: str) -> None:
        secret = secret.strip()
        row.secret_kms = await self.secrets.seal_account(secret) if secret else None
        row.secret_cipher = None
        row.secret_tail = secret[-4:] if secret else ""

    async def _ensure_name_free(self, name: str) -> None:
        if await self.session.scalar(select(GwAccount.id).where(GwAccount.name == name)):
            raise _name_taken(name)

    async def _save(self, row: GwAccount) -> None:
        name = row.name
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if "uq_gw_account_tenant_uuid_name" not in str(exc.orig):
                raise
            raise _name_taken(name) from exc

    async def _configured_target(self, account_uuid: UUID) -> tuple[str | None, Interface | None]:
        if account_uuid == UUID(int=0):
            return None, None
        row = (
            await self.session.execute(
                select(GwRoute.upstream_model, GwModel.caps)
                .join(GwModel, GwModel.uuid == GwRoute.model_uuid)
                .where(GwRoute.account_uuid == account_uuid)
                .order_by(GwRoute.priority, GwRoute.created_at)
                .limit(1)
            )
        ).first()
        if row is None:
            return None, None
        return str(row[0]), probe_interface(ModelCaps.from_json(row[1]))

    async def probe(
        self,
        ref: AccountRef,
        client: UpstreamClient,
        *,
        upstream_model: str | None = None,
        interface: Interface | None = None,
    ) -> ProbeResult:
        try:
            ref = replace(ref, secret=PlainSecret(await ref.secret.reveal()))
        except SecretUnavailable as exc:
            return ProbeResult(ok=False, steps=[ProbeStep(t("probe.readSecret"), False, said(exc))])
        dialect = self.catalog.dialect(ref.provider)
        result = ProbeResult(ok=True)
        http = client.client(ref.egress)
        try:
            models = await dialect.list_models(ref, http)
            result.upstream_models = models
            if models is not None:
                result.steps.append(
                    ProbeStep(t("probe.listModels"), True, t("probe.models", count=len(models)))
                )
        except Exception as exc:
            result.ok = False
            result.steps.append(ProbeStep(t("probe.listModels"), False, _brief(exc)))

        cfg_model, cfg_interface = (
            await self._configured_target(ref.uuid) if not upstream_model else (None, None)
        )
        model = upstream_model or cfg_model or next(iter(result.upstream_models or ()), None)
        if model:
            step = await self._probe_call(
                ref, client, model, interface or cfg_interface or Interface.CHAT
            )
            result.steps.append(step)
            result.ok = result.ok and step.ok
        try:
            balance = await dialect.balance(ref, http)
            if balance is not None:
                result.balance = balance
                result.steps.append(
                    ProbeStep(
                        t("probe.checkBalance"),
                        balance > 0,
                        t("probe.balance", balance=str(balance)),
                    )
                )
                if balance <= 0:
                    result.ok = False
        except Exception as exc:
            result.steps.append(ProbeStep(t("probe.checkBalance"), False, _brief(exc)))

        if not result.steps:
            result.ok = False
            result.steps.append(
                ProbeStep(
                    t("probe.credentials"),
                    False,
                    t("probe.needsModel"),
                )
            )
        return result

    async def _probe_call(
        self, ref: AccountRef, client: UpstreamClient, model: str, interface: Interface
    ) -> ProbeStep:
        dialect = self.catalog.dialect(ref.provider)
        body: dict[str, Any]
        if interface in (Interface.EMBEDDING, Interface.RERANK):
            if not ref.endpoints.get(Format.OPENAI):
                return ProbeStep(t("probe.model", model=model), False, t("probe.needsOpenai"))
            fmt = Format.OPENAI
            if interface is Interface.EMBEDDING:
                step_name = t("probe.embedding", model=model)
                op, body = Op.EMBEDDINGS, {"model": model, "input": "hi"}
            else:
                step_name = t("probe.reranking", model=model)
                op, body = Op.RERANK, {"model": model, "query": "hi", "documents": ["hi"]}
        else:
            order = (Format.ANTHROPIC, Format.OPENAI, Format.GOOGLE)
            registered = [f for f in order if ref.endpoints.get(f)]
            if not registered:
                return ProbeStep(t("probe.sendOne"), False, t("probe.noAddress"))
            fmt = registered[0]
            step_name = t("probe.oneToken", model=model)
            hello = [{"role": "user", "content": "hi"}]
            match fmt:
                case Format.ANTHROPIC:
                    op, body = Op.MESSAGES, {"model": model, "max_tokens": 1, "messages": hello}
                case Format.OPENAI:
                    op, body = Op.CHAT, {"model": model, "max_tokens": 1, "messages": hello}
                case _:
                    op, body = (
                        Op.GENERATE,
                        {
                            "contents": [{"role": "user", "parts": [{"text": "hi"}]}],
                            "generationConfig": {"maxOutputTokens": 1},
                        },
                    )
        secret = await ref.secret.reveal()
        headers = {"content-type": "application/json", **dialect.auth(fmt, secret)}
        if fmt is Format.ANTHROPIC:
            headers.setdefault("anthropic-version", "2023-06-01")
        try:
            resp = await client.send(
                dialect.url(fmt, ref.endpoints[fmt], op, model),
                headers=headers,
                body=body,
                egress=ref.egress,
                stream=False,
                read_timeout_s=60.0,
            )
        except UpstreamError as exc:
            return ProbeStep(step_name, False, exc.failure.message)
        if resp.status_code >= 400:
            failure = dialect.classify(resp.status_code, resp.headers, resp.content)
            return ProbeStep(
                step_name,
                False,
                t("probe.failure", kind=failure.kind.value, problem=failure.message),
            )
        return ProbeStep(step_name, True, t("probe.fine"))

    async def record_check(self, row: GwAccount, result: ProbeResult) -> None:
        row.checked_at = datetime.now(UTC)
        row.check_problem = result.problem
        if result.balance is not None:
            row.balance, row.balance_at = result.balance, row.checked_at
        if result.ok:
            await self.health.clear(row.uuid)


def probe_interface(caps: ModelCaps) -> Interface:
    for interface in (Interface.CHAT, Interface.EMBEDDING, Interface.RERANK):
        if caps.serves(interface):
            return interface
    return Interface.CHAT


def _brief(exc: Exception) -> str:
    return clipped(said(exc) or type(exc).__name__, 200)


def account_fields(data: dict[str, Any]) -> AccountInput:
    return AccountInput(
        name=str(data.get("name") or ""),
        provider=str(data.get("provider") or ""),
        endpoints=dict(data.get("endpoints") or {}),
        secret=data.get("secret"),
        egress=str(data.get("egress") or "direct"),
        first_content_timeout_s=data.get("first_content_timeout_s"),
        balance_alert=Decimal(str(data["balance_alert"]))
        if data.get("balance_alert") is not None
        else None,
        remark=str(data.get("remark") or ""),
        enabled=bool(data.get("enabled", True)),
    )


def _name_taken(name: str) -> Conflict:
    return Conflict(t("account.nameTaken", name=name))
