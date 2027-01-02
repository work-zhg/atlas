from __future__ import annotations

import argparse
import asyncio
import getpass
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

from .access.control import SKILL_REVIEW, SKILL_UPLOAD, Principal
from .check.package import RawPackage, ScanBlocked
from .check.reviewer import ModelReviewer
from .check.service import PackageCheck, SafetyCheck
from .db.session import get_engine, get_sessionmaker
from .drafts.runner import CheckRunner
from .drafts.service import DraftService
from .market.service import MarketService
from .params import CONFIG_KEYS
from .providers.model_platform import CheckModel
from .schemas import CheckOut
from .settings import get_settings
from .store.objects import make_storage
from .versions.service import SkillService, limits_of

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


def _actor_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", help="操作人（默认当前系统用户）")


def _skill_args(parser: argparse.ArgumentParser) -> None:
    _actor_arg(parser)
    parser.add_argument("--tenant", required=True, help="技能所属租户的 uuid")
    skill = parser.add_subparsers(dest="action", required=True)
    publish = skill.add_parser("publish", help="上传、检查，没有风险就发布")
    publish.add_argument("path")
    publish.add_argument("--approve-reason", help="有风险也发布：写明为什么，记在审批记录里")
    for name in ("disable", "enable", "revoke", "adopt"):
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


def _actor(args: argparse.Namespace) -> str:
    return args.actor or getpass.getuser()


async def _with_service(fn: Callable[[SkillService], Awaitable[Any]]) -> Any:
    settings = get_settings()
    storage = make_storage(settings)
    try:
        async with get_sessionmaker()() as session:
            service = SkillService(session=session, storage=storage, settings=settings)
            result = await fn(service)
            await session.commit()
            return result
    finally:
        await get_engine().dispose()


async def _publish(pkg: RawPackage, *, actor: str, reason: str | None) -> tuple[Any, CheckOut]:
    settings = get_settings()
    storage = make_storage(settings)
    model = CheckModel.of(settings)
    runner = CheckRunner(get_sessionmaker(), lambda: storage, SafetyCheck(ModelReviewer(model)))
    who = Principal(actor, frozenset({SKILL_UPLOAD, SKILL_REVIEW}))
    try:
        async with get_sessionmaker()() as session:
            drafts = DraftService(session=session, storage=storage, settings=settings, who=who)
            draft = await drafts.upload(pkg)
            await drafts.commit()
            await runner.run(draft.uuid)
            await session.refresh(draft)
            if reason and not (await drafts.report(draft)).clean:
                await drafts.submit(draft.slug, reason)
                await drafts.approve(draft.slug)
            report = await drafts.report(draft)
            if report.clean:
                draft = await drafts.publish(draft.slug)
            await drafts.commit()
            return draft, report.out()
    finally:
        await model.aclose()
        await get_engine().dispose()


def _print_version(row: Any) -> None:
    print(f"{row.slug}  状态={row.status}  版本={row.version or '-'}")
    print(f"  {row.file_count} 个文件 · {row.size_bytes} 字节 · 含脚本={row.has_scripts}")
    print(f"  {row.content_hash}")


def _print_check(check: CheckOut) -> None:
    for one in check.risks:
        print(f"  ✗ {one.path} 第 {one.line} 行 [{one.item}] {one.text}")
    for left in check.unfinished:
        print(f"  ? {left.path} [{left.item}] 没有查完")


def _load(path: Path) -> RawPackage:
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
        row, check = asyncio.run(
            _publish(_load(Path(args.path)), actor=actor, reason=args.approve_reason)
        )
        _print_version(row)
        _print_check(check)
        if row.version is None:
            print("\n没有发布：上面的风险要先改掉，或者用 --approve-reason 写明为什么可以发布")
            return 1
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

    if args.action == "list":
        for skill, versions in asyncio.run(_with_service(lambda svc: svc.overview())):
            states = ", ".join(
                f"v{v.version}:{v.status}" if v.version else v.status for v in versions
            )
            print(f"{skill.slug:<28} {skill.source:<9} {states}")
        return 0

    raise AssertionError(args.action)


if __name__ == "__main__":
    raise SystemExit(service.main())
