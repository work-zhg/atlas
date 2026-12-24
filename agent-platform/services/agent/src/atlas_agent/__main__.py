"""Atlas 服务的入口与运维命令。

  python -m atlas_agent serve                          起 HTTP 服务（默认 :8000）
  python -m atlas_agent migrate                        升级 Atlas 的库：自己的表，和嵌在同一个库里的
                                                       应用配置、运营接口的表（db/schema.py）
  python -m atlas_agent params | config | openapi      见 atlas_servicekit/service.py
  python -m atlas_agent reassign-threads map.json      TeamFlow 的存量会话改归真实的人（§14）
  python -m atlas_agent backfill-agent-identity        存量 Agent 补数字员工、登记 AtlasAgent
                                                       （数字员工设计 §12，迁移 0023 之后）
  python -m atlas_agent register-agent-keys            存量智能体在模型管理平台上补建客户端 Key
                                                       （「待分配」；已有的不动），
                                                       每行打印 id 与状态
  python -m atlas_agent service-model list             平台服务（会话标题、记忆补记）用哪个模型
  python -m atlas_agent service-model set title --client-type Service --client-code session-title \
                        --model deepseek-flash         配置（要先在模型管理平台建好 Key、分配模型）
  python -m atlas_agent service-model clear title
  python -m atlas_agent kms-migrate                    存量沙箱的令牌从旧列（明文）搬到 KMS 的新列；
                                                       新租户初始化里明文存的上游密钥交 KMS 加密
                                                       （只做还没做的，可以重复跑；
                                                       c4-model/kms/design-kms.html 接入 3）
  python -m atlas_agent purge-legacy-workspaces [--dry-run]
                                                       删掉旧布局的会话文件 {user}/{会话}/…
                                                       （迁移 0044 之后跑一次；files/、skills/、
                                                       home/ 不动）
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from atlas_appconfig import ConfigKey
from atlas_servicekit import Service
from atlas_tenancy import tenant_log_fields

from .config import Settings, get_settings
from .db.schema import SCHEMA, carry_over_params
from .db.session import get_engine, get_sessionmaker

#: 停机时最多等手上的请求多久。会话 SSE 由交接逻辑主动关，这里兜的是别的长请求（大文件下载）：
#: 不设的话 uvicorn 会无限等下去，拖到被 K8s 强杀
DRAIN_S = 70


def _keys(settings: Settings) -> Iterable[ConfigKey[Any]]:
    from .runtime_config import RuntimeConfig

    return RuntimeConfig(settings, None).config.keys.values()  # type: ignore[arg-type]


service = Service(
    "agent",
    settings=get_settings,
    schema=SCHEMA,
    keys=_keys,
    log_fields=tenant_log_fields,
    after_migrate=carry_over_params,
)
migrate = service.migrate


@service.server(options=lambda _: {"graceful_s": DRAIN_S})
def serve() -> Any:
    from .main import create_app

    return create_app()


@service.command("kms-migrate", help="存量沙箱的令牌、明文存的上游密钥交 KMS 加密（可以重复跑）")
def kms_migrate(_: argparse.Namespace) -> int:
    from .kms import get_kms, migrate_sandbox_tokens
    from .ops.setup import SetupStore
    from .runtime_config import RuntimeConfig

    async def run() -> tuple[int, int, int]:
        kms = get_kms()
        try:
            ok, failed = await migrate_sandbox_tokens(kms, get_sessionmaker())
            runtime = RuntimeConfig(get_settings(), get_sessionmaker())
            sealed = await SetupStore(runtime.config, runtime.keys).seal_legacy(by="kms-migrate")
            return ok, failed, sealed
        finally:
            await kms.aclose()
            await get_engine().dispose()

    ok, failed, sealed = asyncio.run(run())
    print(f"沙箱令牌：搬了 {ok} 条，失败 {failed} 条")
    print(f"新租户初始化的上游密钥：加密了 {sealed} 个")
    return 1 if failed else 0


@service.command(
    "purge-legacy-workspaces",
    help="删掉旧布局的会话文件 {user}/{会话 id}/…（用户文件已改放 {user}/files/）",
    args=lambda p: p.add_argument("--dry-run", action="store_true", help="只列出来，不删"),
)
def purge_legacy_workspaces(args: argparse.Namespace) -> int:
    from .providers.filesystem import make_s3_client
    from .providers.filesystem.legacy import purge_legacy_workspaces as purge

    settings = get_settings()
    if not settings.workspace_configured:
        print("✗ 没有配置对象存储（OSS_BUCKET）", file=sys.stderr)
        return 1
    found = purge(make_s3_client(settings), settings.oss_bucket or "", dry_run=args.dry_run)
    for p in found:
        print(f"{p.prefix}\t{p.objects} 个对象\t{p.size / 1024 / 1024:.1f} MB")
    verb = "将删除" if args.dry_run else "已删除"
    print(f"{verb} {len(found)} 个旧会话目录、{sum(p.objects for p in found)} 个对象")
    return 0


@service.command(
    "reassign-threads",
    help="按映射 {会话 id: 用户 id} 改写会话所有者（TeamFlow export-thread-owners 导出）",
    args=lambda p: p.add_argument("map", help="JSON 文件；- 表示从标准输入读"),
)
def reassign_threads(args: argparse.Namespace) -> None:
    from .auth.reassign import reassign_threads as reassign

    raw = sys.stdin.read() if args.map == "-" else Path(args.map).read_text("utf-8")
    print(asyncio.run(reassign(json.loads(raw))))


def _identity_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--uc-url", default=None)
    parser.add_argument("--dry-run", action="store_true", help="只统计，不写")


@service.command(
    "backfill-agent-identity",
    help="存量 Agent 补建数字员工、在用户中心登记（创建者 OWNER，已启用的根部门含下级 READ）",
    args=_identity_args,
)
def backfill_agent_identity(args: argparse.Namespace) -> None:
    from .auth.backfill import backfill_agent_identity as backfill
    from .auth.uc import UCClient

    settings = get_settings()
    if args.uc_url:
        settings = settings.model_copy(update={"uc_base_url": args.uc_url})

    async def run() -> dict[str, object]:
        uc = UCClient(settings)
        try:
            return await backfill(uc, dry_run=args.dry_run)
        finally:
            await uc.aclose()

    print(json.dumps(asyncio.run(run()), ensure_ascii=False, indent=2))


@service.command(
    "register-agent-keys",
    help="存量智能体在模型管理平台上补建客户端 Key（待分配；已有的不动）",
)
def register_agent_keys(_: argparse.Namespace) -> None:
    from sqlalchemy import select

    from .db.models import Agent
    from .providers.llm.model_platform import ModelPlatformClient

    async def run() -> None:
        try:
            async with get_sessionmaker()() as session:
                live = select(Agent).where(Agent.status != "archived")
                rows = list(await session.scalars(live))
        finally:
            await get_engine().dispose()
        client = ModelPlatformClient(get_settings())
        # 逐个：命令行里登记，一个智能体一把 Key；重跑只补没登记的
        for agent in rows:
            key = await client.agent_key(agent.agent_uuid, agent.name)
            print(f"{agent.agent_uuid}\t{key.status}\t{agent.name}")

    asyncio.run(run())


def _service_model_args(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    set_ = actions.add_parser("set")
    set_.add_argument("purpose", help="title | memory_backfill | approval_judge")
    set_.add_argument("--client-type", required=True)
    set_.add_argument("--client-code", required=True)
    set_.add_argument("--model", required=True)
    actions.add_parser("clear").add_argument("purpose")


@service.command(
    "service-model",
    help="平台服务（会话标题、记忆补记、自动模式判断器）用模型管理平台上的哪把 Key、哪个模型",
    args=_service_model_args,
)
def service_model(args: argparse.Namespace) -> None:
    from .redisx import shared_notices
    from .services.service_models import ServiceModelService

    async def run() -> None:
        try:
            async with get_sessionmaker()() as session:
                models = ServiceModelService(session, get_settings(), shared_notices())
                if args.action == "set":
                    await models.set(
                        args.purpose,
                        client_type=args.client_type,
                        client_code=args.client_code,
                        model=args.model,
                        actor=None,
                    )
                elif args.action == "clear":
                    await models.clear(args.purpose)
                await session.commit()
                for v in await models.list():
                    where = f"{v.client_type}:{v.client_code} / {v.model}" if v.model else "—"
                    state = "✓" if v.ready else f"✗ {v.problem}"
                    print(f"{v.name}（{v.purpose}）  {where}  {state}")
        finally:
            # 停下来之前会等通知发完：在跑的副本靠它马上用上新配置
            await shared_notices().stop()
            await get_engine().dispose()

    asyncio.run(run())


main = service.main


if __name__ == "__main__":
    raise SystemExit(service.main())
