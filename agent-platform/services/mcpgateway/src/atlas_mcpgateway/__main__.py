from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import atlas_appconfig
import atlas_opsapi
from atlas_kmsclient import KmsClient
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service
from atlas_tenancy import TenantScope, TenantSweep, tenant_log_fields
from sqlalchemy import select

from . import wiring
from .access.cleanup import StandInCleanup
from .access.key_access import AccessCache
from .access.unmoved import UnmovedKeys
from .access.usercenter import UserCenter, UserCenterGateway
from .catalog.provision import add_service
from .catalog.repository import ServiceRepository
from .catalog.service import ServiceCatalog
from .db.models import ApiKey, McpPlatformService, McpService
from .db.session import get_engine, get_sessionmaker
from .errors import GatewayError
from .kms import CLIENT_KEY, UPSTREAM_KEY, kms_client, seal
from .params import CONFIG_KEYS
from .settings import get_settings
from .upstream.gateway import UpstreamGateway

logger = logging.getLogger(__name__)

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)

CALL_GRACE_S = 120

service = Service(
    "mcpgateway",
    settings=get_settings,
    schema=SCHEMA,
    keys=lambda _: CONFIG_KEYS,
    log_fields=tenant_log_fields,
)
migrate = service.migrate


@service.server(options=lambda _: {"graceful_s": CALL_GRACE_S})
def serve() -> Any:
    from .api.app import create_app

    return create_app()


def _service_args(parser: argparse.ArgumentParser) -> None:
    owner = parser.add_mutually_exclusive_group(required=True)
    owner.add_argument("--tenant", help="服务所属租户的 uuid")
    owner.add_argument(
        "--platform", action="store_true", help="平台服务：不属于任何租户，所有租户可见"
    )
    svc = parser.add_subparsers(dest="action", required=True)
    svc.add_parser("list")
    ref = svc.add_parser("refresh", help="MCP 代理：立即从上游拉一次工具定义")
    ref.add_argument("name")
    add = svc.add_parser("add", help="按文件登记一个服务（已存在就跳过）")
    add.add_argument("--file", required=True, help="登记文件（JSON / YAML）；- = 标准输入")
    add.add_argument("--owner-account", help="登记人（成为所有者）的用户中心账号；平台服务不用")


async def _with_catalog(
    fn: Callable[[ServiceCatalog, UserCenterGateway], Awaitable[Any]], *, platform: bool = False
) -> Any:
    settings = get_settings()
    uc = UserCenterGateway(settings.uc_base_url)
    kms = kms_client(settings)
    upstream = UpstreamGateway(settings, kms)
    try:
        async with get_sessionmaker()() as session:
            catalog = wiring.catalog(session, uc, upstream, platform=platform)
            result = await fn(catalog, uc)
            await session.commit()
            return result
    finally:
        await upstream.aclose()
        await kms.aclose()
        await uc.aclose()
        await get_engine().dispose()


_STATES = {"draft": "草稿", "enabled": "启用", "disabled": "停用"}


def _print_service(row: Any) -> None:
    state = _STATES[row.status] + ("（平台）" if row.platform else "")
    fetched = f"  拉取失败：{row.fetch_error}" if row.fetch_error else ""
    print(f"{row.name:<16} {row.kind:<5} {row.visibility:<8} {state}{fetched}")


def _load_spec(path: str) -> dict[str, Any]:
    import yaml

    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    spec = yaml.safe_load(text)
    if not isinstance(spec, dict) or not spec.get("name") or not spec.get("kind"):
        raise GatewayError("登记文件要有 name、kind")
    return spec


@service.command("service", help="登记、列出、刷新 MCP 服务", args=_service_args)
def service_command(args: argparse.Namespace) -> int:
    if args.platform:
        return _service_command(args)
    with TenantScope.enter(UUID(args.tenant)):
        return _service_command(args)


def _service_command(args: argparse.Namespace) -> int:
    platform = bool(args.platform)
    if args.action == "add":
        spec = _load_spec(args.file)

        async def _add(catalog: ServiceCatalog, uc: UserCenterGateway) -> Any:
            if platform:
                return await add_service(catalog, spec, owner="ops-cli")
            if not args.owner_account:
                raise GatewayError("租户的服务要写 --owner-account（登记人成为所有者）")
            user = await uc.user_by_account(args.owner_account)
            if user is None:
                raise GatewayError(f"用户中心里没有账号 {args.owner_account}")
            return await add_service(catalog, spec, owner=str(user["id"]))

        row = asyncio.run(_with_catalog(_add, platform=platform))
        if row is None:
            print(f"· MCP 服务 {spec['name']} 已存在，跳过（要改请在管理端上改）")
        else:
            _print_service(row)
        return 0
    if args.action == "list":

        async def _list(catalog: ServiceCatalog, _: UserCenterGateway) -> None:
            rows = await catalog.list(drafts=True)
            tools = await catalog.tools_of(rows)
            for row in rows:
                _print_service(row)
                for tool in tools[row.uuid]:
                    print(f"    {tool.name:<32} {tool.effect:<12} {tool.status}")

        asyncio.run(_with_catalog(_list, platform=platform))
        return 0

    async def _refresh(catalog: ServiceCatalog, _: UserCenterGateway) -> Any:
        return await catalog.refresh(await catalog.get(args.name))

    _print_service(asyncio.run(_with_catalog(_refresh)))
    return 0


async def kms_migrate(kms: KmsClient) -> dict[str, tuple[int, int]]:
    sessionmaker = get_sessionmaker()

    async def move_service(model: Any, uuid: UUID) -> None:
        async with sessionmaker() as session:
            row = await session.scalar(select(model).where(model.uuid == uuid).with_for_update())
            if row is None or row.credential_secret_kms or not row.credential_secret:
                return
            row.credential_secret_kms = await seal(kms, UPSTREAM_KEY, row.credential_secret)
            await session.commit()

    async def fetch_services() -> list[tuple[UUID, UUID]]:
        async with sessionmaker() as session:
            rows = await session.execute(
                select(McpService.uuid, McpService.tenant_uuid).where(
                    McpService.credential_secret_kms.is_(None),
                    McpService.credential_secret.is_not(None),
                )
            )
            return list(rows.tuples())

    async def fetch_keys() -> list[tuple[UUID, UUID]]:
        async with sessionmaker() as session:
            rows = await session.execute(
                select(ApiKey.uuid, ApiKey.tenant_uuid).where(
                    ApiKey.key_type == "client",
                    ApiKey.secret_kms.is_(None),
                    ApiKey.secret.is_not(None),
                )
            )
            return list(rows.tuples())

    async def move_key(uuid: UUID) -> None:
        async with sessionmaker() as session:
            key = await session.scalar(select(ApiKey).where(ApiKey.uuid == uuid).with_for_update())
            if key is None or key.secret_kms or not key.secret:
                return
            key.secret_kms = await seal(kms, CLIENT_KEY, key.secret)
            await session.commit()

    async def move_tenant_service(uuid: UUID) -> None:
        await move_service(McpService, uuid)

    report = {
        "服务的上游凭据": await TenantSweep.each(fetch_services, move_tenant_service),
        "智能体 Key 原文": await TenantSweep.each(fetch_keys, move_key),
    }
    async with sessionmaker() as session:
        platform = list(
            await session.scalars(
                select(McpPlatformService.uuid).where(
                    McpPlatformService.credential_secret_kms.is_(None),
                    McpPlatformService.credential_secret.is_not(None),
                )
            )
        )
    ok = failed = 0
    # 逐个：一次性的搬迁命令，一个服务一个事务，中断了重跑接着搬
    for uuid in platform:
        try:
            await move_service(McpPlatformService, uuid)
            ok += 1
        except Exception:
            failed += 1
            logger.exception("平台服务 %s 的上游凭据没搬成", uuid)
    report["平台服务的上游凭据"] = (ok, failed)
    return report


@service.command("kms-migrate", help="上游凭据、智能体 Key 原文从旧列搬到 KMS（可重复跑）")
def kms_migrate_command(_: argparse.Namespace) -> int:
    async def run() -> dict[str, tuple[int, int]]:
        kms = kms_client(get_settings())
        try:
            return await kms_migrate(kms)
        finally:
            await kms.aclose()
            await get_engine().dispose()

    report = asyncio.run(run())
    for what, (ok, failed) in report.items():
        print(f"{what}：搬了 {ok} 条，失败 {failed} 条")
    return 1 if any(failed for _, failed in report.values()) else 0


@dataclass
class MoveReport:
    total: int = 0
    skipped: dict[str, tuple[str, ...]] = field(default_factory=dict)
    left: dict[str, str] = field(default_factory=dict)


async def move_keys(uc: UserCenter) -> MoveReport:
    sessionmaker = get_sessionmaker()
    report = MoveReport()

    async def fetch() -> list[tuple[UUID, UUID]]:
        async with sessionmaker() as session:
            rows = await session.execute(
                select(ApiKey.uuid, ApiKey.tenant_uuid).where(ApiKey.moved.is_(False))
            )
            found = list(rows.tuples())
        report.total = len(found)
        return found

    async def move(uuid: UUID) -> None:
        async with sessionmaker() as session:
            key = await session.scalar(select(ApiKey).where(ApiKey.uuid == uuid))
            if key is None:
                return
            label = f"{key.name}（{key.target}）"
            keys = UnmovedKeys(session, uc, AccessCache(uc, 0), ServiceRepository(session))
            try:
                moved = await keys.move(key, actor="move-keys")
                await session.commit()
            except GatewayError as exc:
                report.left[label] = str(exc)
                return
            if moved.skipped:
                report.skipped[label] = moved.skipped

    _, crashed = await TenantSweep.each(fetch, move)
    if crashed:
        report.left[f"另外 {crashed} 把"] = "出错了，原因见上面的日志"
    return report


async def _with_user_center[T](fn: Callable[[UserCenter], Awaitable[T]]) -> T:
    uc = UserCenterGateway(get_settings().uc_base_url)
    try:
        return await fn(uc)
    finally:
        await uc.aclose()
        await get_engine().dispose()


@service.command("move-keys", help="旧 Key 的授权从用户中心搬到网关（可重复跑）")
def move_keys_command(_: argparse.Namespace) -> int:
    report = asyncio.run(_with_user_center(move_keys))
    print(f"没搬的旧 Key 一共 {report.total} 把，这次搬好 {report.total - len(report.left)} 把")
    for label, names in report.skipped.items():
        print(f"  {label}：网关里已经没有这些服务或工具，没有抄：{'、'.join(names)}")
    for label, reason in report.left.items():
        print(f"  没搬 {label}：{reason}")
    return 0


def _retire_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--yes", action="store_true", help="真的注销，不能恢复；不写只列出来")


async def retire_stand_ins(uc: UserCenter, *, confirmed: bool) -> int:
    cleanup = StandInCleanup(get_sessionmaker(), uc)
    survey = await cleanup.survey()
    print(f"网关在用户中心建过的数字员工：{len(survey.stand_ins)} 个")
    names = {s["id"]: f"{s['name']}（{s['id']}）" for s in survey.stand_ins}
    for uid, found in survey.granted_elsewhere.items():
        print(f"  {names[uid]} 还被另外授过，注销以后就没有了：{'；'.join(found)}")
    if survey.unmoved:
        print(f"还有 {survey.unmoved} 把 Key 没搬，不能注销：先跑 move-keys")
        return 1
    if not confirmed:
        print("只是列出来，什么都没动。确认以后加 --yes 再跑一次")
        return 0
    done = await cleanup.retire(survey.stand_ins)
    print(
        f"注销了 {done.done} 个，等 Git 账号关掉 {len(done.waiting)} 个，失败 {len(done.failed)} 个"
    )
    for uid, reason in done.failed.items():
        print(f"  没注销成 {names[uid]}：{reason}")
    if done.waiting:
        print("等 Git 账号关掉的已经停用，过几分钟再跑一次")
    if done.tools_left:
        print(f"{done.tools_left} 家企业的「MCP 工具」数据没有删成，原因见日志，再跑一次会接着删")
    return 1 if done.waiting or done.failed or done.tools_left else 0


@service.command(
    "retire-stand-ins", help="注销以前给 Key 建的数字员工（先全部搬完）", args=_retire_args
)
def retire_stand_ins_command(args: argparse.Namespace) -> int:
    async def run(uc: UserCenter) -> int:
        return await retire_stand_ins(uc, confirmed=args.yes)

    return asyncio.run(_with_user_center(run))


if __name__ == "__main__":
    raise SystemExit(service.main())
