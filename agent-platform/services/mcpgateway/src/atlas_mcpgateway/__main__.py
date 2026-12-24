"""MCP 网关的入口与运维命令。

    python -m atlas_mcpgateway serve                     起 HTTP 服务（默认 :8070）
    python -m atlas_mcpgateway migrate                   升级网关库到最新
    python -m atlas_mcpgateway params | config | openapi    见 atlas_servicekit/service.py
    python -m atlas_mcpgateway service --tenant <租户 uuid> list
    python -m atlas_mcpgateway service --tenant <租户 uuid> refresh <服务名>
                                     MCP 代理：立即从上游拉一次工具定义
    python -m atlas_mcpgateway service --tenant <租户 uuid> add --file <spec.json|-> \
                                     --owner-account admin
                                     按文件登记一个服务（部署脚本用；已存在就跳过）
    python -m atlas_mcpgateway service --platform add --file <spec.json|->
    python -m atlas_mcpgateway service --platform list
                                     平台服务（例如知识库）：不属于任何租户，所有租户可见，只能这样登记
    python -m atlas_mcpgateway kms-migrate
                                     上游凭据、智能体 Key 原文从旧列（明文）搬到 KMS 密文的新列
                                     （只做新列还空着的，可以重复跑；见 design-kms.html 接入 3）

★ 服务归租户（多租户）：service 命令都要写明是哪个租户的，在它里面登记、列出、刷新；
  平台服务写 --platform。

★ 登记服务、管理 Key、授权都在管理端页面上做（管理接口）；命令行只留部署要用的。
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Awaitable, Callable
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
from .access.usercenter import UserCenterGateway
from .catalog.provision import add_service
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

#: 停机时最多等手上的工具调用多久（部署清单的 terminationGracePeriodSeconds 要比它长）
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
            catalog = wiring.catalog(session, settings, uc, upstream, platform=platform)
            result = await fn(catalog, uc)
            await session.commit()
            return result
    finally:
        await upstream.aclose()
        await kms.aclose()
        await uc.aclose()
        await get_engine().dispose()


def _print_service(row: Any) -> None:
    state = ("启用" if row.status == "enabled" else "停用") + ("（平台）" if row.platform else "")
    fetched = f"  拉取失败：{row.fetch_error}" if row.fetch_error else ""
    print(f"{row.name:<16} {row.kind:<5} {row.visibility:<8} {state}{fetched}")


def _load_spec(path: str) -> dict[str, Any]:
    """登记文件：管理接口 POST /services 的请求体，外加 REST 手工定义的 tools。

    ★ 凭据的值（credential.secret）不入库：部署脚本从 .env 填进去，经标准输入（path = -）传进 Pod。
    """
    import yaml

    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    spec = yaml.safe_load(text)  # JSON 是 YAML 的子集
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
                # 平台服务不在用户中心登记数据对象，也没有所有者：登记人只记个名字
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
            rows = await catalog.list()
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
    """旧列 → 新列：上游凭据、智能体 Key 原文逐行交 KMS 加密，写进新列。→ {种类: (成功, 失败)}

    只做新列还空着的行，可以重复跑、中途停了接着跑；旧列先留着，下个版本删。
    （Key 的摘要、末 4 位在迁移 g0006 里已经算好，认 Key 不等这一步。）
    """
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
    # 平台服务不属于任何租户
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


if __name__ == "__main__":
    raise SystemExit(service.main())
