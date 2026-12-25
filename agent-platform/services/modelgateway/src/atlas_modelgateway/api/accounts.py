from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter

from ..accounts import AccountInput, AccountService
from ..auth import ManagerDep, OperatorDep
from ..db.models import GwAccount
from .deps import (
    AccountsDep,
    CatalogDep,
    ProbeClientDep,
)
from .schemas import (
    AccountDraftTest,
    AccountIn,
    AccountOut,
    AccountTestIn,
    ProbeOut,
    ProbeStepOut,
    ProviderOut,
)
from .views import (
    account_out,
    provider_out,
)

AccountsRouter = APIRouter(prefix="/api/v1", tags=["accounts"])


@AccountsRouter.get("/providers", response_model=list[ProviderOut])
async def providers(_: OperatorDep, catalog: CatalogDep) -> list[ProviderOut]:
    return [provider_out(s) for s in catalog.providers()]


def _account_input(body: AccountIn) -> AccountInput:
    return AccountInput(
        name=body.name,
        provider=body.provider,
        endpoints=body.endpoints,
        secret=body.secret,
        egress=body.egress,
        first_content_timeout_s=body.first_content_timeout_s,
        balance_alert=body.balance_alert,
        remark=body.remark,
        enabled=body.enabled,
    )


async def _accounts_out(
    accounts: AccountService, rows: list[GwAccount], catalog: CatalogDep
) -> list[AccountOut]:
    status = await accounts.status(rows)
    counts = await accounts.route_counts()
    return [account_out(r, status[r.uuid], counts.get(r.uuid, 0), catalog) for r in rows]


def _probe_out(result: Any) -> ProbeOut:
    return ProbeOut(
        ok=result.ok,
        steps=[ProbeStepOut(name=s.name, ok=s.ok, message=s.message) for s in result.steps],
        upstream_models=result.upstream_models,
        balance=result.balance,
    )


@AccountsRouter.get("/accounts", response_model=list[AccountOut])
async def list_accounts(
    _: ManagerDep, accounts: AccountsDep, catalog: CatalogDep
) -> list[AccountOut]:
    return await _accounts_out(accounts, await accounts.list(), catalog)


@AccountsRouter.post("/accounts", response_model=AccountOut, status_code=201)
async def create_account(
    body: AccountIn, operator: ManagerDep, accounts: AccountsDep, catalog: CatalogDep
) -> AccountOut:
    row = await accounts.create(_account_input(body), actor=operator.uid)
    return (await _accounts_out(accounts, [row], catalog))[0]


@AccountsRouter.post("/accounts/test", response_model=ProbeOut)
async def test_draft_account(
    body: AccountDraftTest, _: ManagerDep, accounts: AccountsDep, client: ProbeClientDep
) -> ProbeOut:
    data = _account_input(body)
    accounts._validate(data, creating=True)
    draft = GwAccount(
        uuid=UUID(int=0),
        name=data.name,
        provider=data.provider,
        endpoints=data.endpoints,
        egress=data.egress,
    )
    ref = accounts.ref(draft, secret=data.secret or "")
    return _probe_out(await accounts.probe(ref, client, upstream_model=body.upstream_model))


@AccountsRouter.get("/accounts/{account_id}", response_model=AccountOut)
async def get_account(
    account_id: UUID, _: ManagerDep, accounts: AccountsDep, catalog: CatalogDep
) -> AccountOut:
    return (await _accounts_out(accounts, [await accounts.get(account_id)], catalog))[0]


@AccountsRouter.put("/accounts/{account_id}", response_model=AccountOut)
async def update_account(
    account_id: UUID,
    body: AccountIn,
    operator: ManagerDep,
    accounts: AccountsDep,
    catalog: CatalogDep,
) -> AccountOut:
    row = await accounts.update(
        await accounts.get(account_id), _account_input(body), actor=operator.uid
    )
    return (await _accounts_out(accounts, [row], catalog))[0]


@AccountsRouter.post("/accounts/{account_id}/test", response_model=ProbeOut)
async def test_account(
    account_id: UUID,
    body: AccountTestIn,
    _: ManagerDep,
    accounts: AccountsDep,
    client: ProbeClientDep,
) -> ProbeOut:
    row = await accounts.get(account_id)
    result = await accounts.probe(accounts.ref(row), client, upstream_model=body.upstream_model)
    await accounts.record_check(row, result)
    return _probe_out(result)


@AccountsRouter.post("/accounts/{account_id}/enable", response_model=AccountOut)
async def enable_account(
    account_id: UUID, operator: ManagerDep, accounts: AccountsDep, catalog: CatalogDep
) -> AccountOut:
    row = await accounts.get(account_id)
    await accounts.set_enabled(row, True, actor=operator.uid)
    return (await _accounts_out(accounts, [row], catalog))[0]


@AccountsRouter.post("/accounts/{account_id}/disable", response_model=AccountOut)
async def disable_account(
    account_id: UUID, operator: ManagerDep, accounts: AccountsDep, catalog: CatalogDep
) -> AccountOut:
    row = await accounts.get(account_id)
    await accounts.set_enabled(row, False, actor=operator.uid)
    return (await _accounts_out(accounts, [row], catalog))[0]


@AccountsRouter.delete("/accounts/{account_id}")
async def delete_account(
    account_id: UUID, operator: ManagerDep, accounts: AccountsDep
) -> dict[str, bool]:
    await accounts.delete(await accounts.get(account_id), actor=operator.uid)
    return {"deleted": True}
