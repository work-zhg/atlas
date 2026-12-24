"""技能应用的入口与运维命令。

    python -m atlas_skill serve                       起 HTTP 服务（默认 :8020）
    python -m atlas_skill migrate                     升级技能库到最新（含运营接口、应用配置的表）
    python -m atlas_skill params | config | openapi    见 atlas_servicekit/service.py
    python -m atlas_skill skill --tenant <租户 uuid> publish <目录|zip>   上传到这个租户（待审查）
    python -m atlas_skill skill --tenant <租户 uuid> approve|reject <upload_id> --note …
    python -m atlas_skill skill --tenant <租户 uuid> disable|enable|revoke|rescan <slug> <version>
    python -m atlas_skill skill --tenant <租户 uuid> adopt <slug> <version>  登记桶根已有的技能
    python -m atlas_skill skill --tenant <租户 uuid> list
    python -m atlas_skill market publish <目录|zip>   发布到技能市场（产品自带的技能）
    python -m atlas_skill market list
    python -m atlas_skill market install --tenant <租户 uuid> slug[@版本] …   给租户装

★ 租户技能的命令都要写明是哪个租户的（多租户）；技能市场不属于任何租户（用户 11-19 定）。

★ 命令行与 HTTP 调同一个 SkillService —— 发布规则只有一份实现。
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service
from atlas_tenancy import TenantScope, tenant_log_fields

from .check.package import ScanBlocked
from .check.service import PackageCheck
from .db.session import get_engine, get_sessionmaker
from .market.service import MarketService
from .params import CONFIG_KEYS
from .settings import get_settings
from .store.objects import make_storage
from .versions.service import SkillService, limits_of
from .versions.status import VersionStatus

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)

service = Service(
    "skill",
    settings=get_settings,
    schema=SCHEMA,
    keys=lambda _: CONFIG_KEYS,
    log_fields=tenant_log_fields,
)
migrate = service.migrate


@service.server()
def serve() -> Any:
    from .api.app import create_app

    return create_app(cors_origins=get_settings().cors_origins)


# ───────────────────────────────────────────── 参数


def _actor_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", help="操作人（默认当前系统用户）")


def _skill_args(parser: argparse.ArgumentParser) -> None:
    _actor_arg(parser)
    parser.add_argument("--tenant", required=True, help="技能所属租户的 uuid")
    skill = parser.add_subparsers(dest="action", required=True)
    publish = skill.add_parser("publish")
    publish.add_argument("path")
    publish.add_argument("--source", default="tenant", choices=["tenant", "imported"])
    publish.add_argument("--origin-url")
    publish.add_argument("--reviewed-by", help="含脚本时必须：审查人（不能是自己）")
    publish.add_argument("--note")
    for name in ("approve", "reject"):
        p = skill.add_parser(name)
        p.add_argument("upload_id")
        p.add_argument("--reviewer")
        p.add_argument("--note", required=True)
    for name in ("disable", "enable", "revoke", "adopt", "rescan"):
        p = skill.add_parser(name)
        p.add_argument("slug")
        p.add_argument("version", type=int)
        if name in ("disable", "enable", "revoke"):
            p.add_argument("--reason", required=name == "revoke")
    skill.add_parser("list")


def _market_args(parser: argparse.ArgumentParser) -> None:
    _actor_arg(parser)
    market_sub = parser.add_subparsers(dest="action", required=True)
    mpub = market_sub.add_parser("publish", help="发布一个版本到技能市场")
    mpub.add_argument("path")
    market_sub.add_parser("list")
    minst = market_sub.add_parser("install", help="给租户装")
    minst.add_argument("--tenant", required=True, help="租户 uuid")
    minst.add_argument("skills", nargs="+", help="slug 或 slug@版本")


# ───────────────────────────────────────────── skill / market


def _actor(args: argparse.Namespace) -> str:
    return args.actor or getpass.getuser()


async def _with_service(fn: Callable[[SkillService], Awaitable[Any]]) -> Any:
    settings = get_settings()
    storage = make_storage(settings)
    try:
        async with get_sessionmaker()() as session:
            service = SkillService(session=session, storage=storage, settings=settings)
            result = await fn(service)
            await service.commit()  # 提交之后再删发布、被拒的草稿
            return result
    finally:
        await get_engine().dispose()


def _print_version(row: Any) -> None:
    content = row.scan_result.get("content", {})
    similar = row.scan_result.get("similarity", {})
    print(f"{row.slug}  状态={row.status}  版本={row.version or '-'}  上传 id={row.uuid}")
    print(f"  {row.file_count} 个文件 · {row.size_bytes} 字节 · 含脚本={row.has_scripts}")
    print(f"  {row.content_hash}")
    for hit in content.get("hits", [])[:20]:
        print(f"  ⚠ {hit}")
    for hit in similar.get("hits", []):
        print(f"  ⚠ {hit}")


def _load(path: Path) -> Any:
    limits = limits_of(get_settings())
    if path.is_dir():
        return PackageCheck.load_dir(path, limits)
    return PackageCheck.load_zip(path.read_bytes(), limits)


def _blocked(exc: ScanBlocked) -> int:
    print(f"✗ {exc.message}", file=sys.stderr)
    for hit in exc.hits:
        print(f"  - {hit}", file=sys.stderr)
    return 2


@service.command("skill", help="一个租户的技能", args=_skill_args)
def skill_command(args: argparse.Namespace) -> int:
    with TenantScope.enter(UUID(args.tenant)):
        try:
            return _skill_command(args)
        except ScanBlocked as exc:
            return _blocked(exc)


async def _with_market(fn: Callable[[MarketService], Awaitable[Any]]) -> Any:
    settings = get_settings()
    storage = make_storage(settings)
    try:
        async with get_sessionmaker()() as session:
            result = await fn(MarketService(session=session, storage=storage, settings=settings))
            await session.commit()
            return result
    finally:
        await get_engine().dispose()


@service.command("market", help="技能市场（产品自带的技能，不属于任何租户）", args=_market_args)
def market_command(args: argparse.Namespace) -> int:
    try:
        return _market_command(args)
    except ScanBlocked as exc:
        return _blocked(exc)


def _market_command(args: argparse.Namespace) -> int:
    actor = _actor(args)
    if args.action == "publish":
        pkg = _load(Path(args.path))
        row = asyncio.run(_with_market(lambda svc: svc.publish(pkg, actor=actor)))
        print(f"✓ 技能市场：{row.slug} v{row.version}（{row.file_count} 个文件）")
        return 0
    if args.action == "list":
        for item in asyncio.run(_with_market(lambda svc: svc.listing())):
            states = ", ".join(f"v{v.version}:{v.status}" for v in item.versions)
            print(f"{item.slug:<28} latest={item.latest or '-':<4} {states}")
        return 0
    with TenantScope.enter(UUID(args.tenant)):
        installed = asyncio.run(
            _with_market(lambda svc: svc.install_many(args.skills, actor=actor))
        )
    for one in installed:
        print(f"{'✓ 装好' if one.copied else '· 已有'} {one.slug} v{one.version}")
    return 0


def _skill_command(args: argparse.Namespace) -> int:
    actor = _actor(args)

    if args.action == "publish":
        pkg = _load(Path(args.path))

        async def _publish(svc: SkillService) -> Any:
            row = await svc.ingest(pkg, source=args.source, actor=actor, origin_url=args.origin_url)
            if row.status == VersionStatus.PENDING_REVIEW and args.reviewed_by:
                # 命令行的审查 = 代码评审里的那位 reviewer 签字（设计 §6.1）
                row = await svc.review(
                    row.uuid,
                    reviewer=args.reviewed_by,
                    approve=True,
                    note=args.note or "命令行发布时审查通过",
                )
            return row

        row = asyncio.run(_with_service(_publish))
        _print_version(row)
        if row.status == VersionStatus.PENDING_REVIEW:
            print(
                "\n待本租户的审核人审查。审查后执行：\n"
                f"  python -m atlas_skill skill --tenant {args.tenant} approve {row.uuid}"
                " --reviewer <审查人> --note <意见>"
            )
        return 0

    if args.action in ("approve", "reject"):
        row = asyncio.run(
            _with_service(
                lambda svc: svc.review(
                    UUID(args.upload_id),
                    reviewer=args.reviewer or actor,
                    approve=args.action == "approve",
                    note=args.note,
                )
            )
        )
        _print_version(row)
        return 0

    if args.action in ("disable", "enable", "revoke"):
        row = asyncio.run(
            _with_service(
                lambda svc: svc.change_status(
                    args.slug, args.version, action=args.action, actor=actor, reason=args.reason
                )
            )
        )
        print(f"{row.slug} v{row.version} → {row.status}")
        return 0

    if args.action == "adopt":
        row = asyncio.run(
            _with_service(lambda svc: svc.adopt(args.slug, args.version, actor=actor))
        )
        _print_version(row)
        return 0

    if args.action == "rescan":
        row = asyncio.run(
            _with_service(lambda svc: svc.rescan(args.slug, args.version, actor=actor))
        )
        print(json.dumps(row.scan_result["history"][-1], ensure_ascii=False, indent=2))
        return 0

    if args.action == "list":
        items = asyncio.run(_with_service(lambda svc: svc.admin_list()))
        for item in items:
            states = ", ".join(
                f"v{v.version}:{v.status}" if v.version else f"{v.status}({str(v.id)[:8]})"
                for v in item.versions
            )
            print(f"{item.slug:<28} {item.source:<9} latest={item.latest or '-':<4} {states}")
        return 0

    raise AssertionError(args.action)


if __name__ == "__main__":
    raise SystemExit(service.main())
