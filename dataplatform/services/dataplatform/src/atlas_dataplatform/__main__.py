"""数据平台的入口与运维命令（kubectl exec 进 Pod 里跑）。

python -m atlas_dataplatform serve       目录、调度、企业发布库、运维接口（默认 :8140）
python -m atlas_dataplatform worker      执行器：领任务、起同步 Pod、发加工 SQL（探针也在 :8140）
python -m atlas_dataplatform migrate     升级元数据库（本服务的表，和运营接口库、应用配置库的表）
python -m atlas_dataplatform params list | params seed 文件.json
                                         系统参数：列出声明；部署时写初始值（只写还没覆盖的）
python -m atlas_dataplatform bootstrap [--compute-node 主机名:9050 …] [--rotate]
                                         装好 StarRocks、加了计算节点之后跑：登记计算节点；第一次
                                         再建库、三个平台账号、只读角色。root 密码从标准输入读；
                                         账号密码随机生成，加密存进元数据库。--rotate：再换一遍密码
python -m atlas_dataplatform sources list
                                         登记了哪些业务库（JSON：编码、状态、为什么读不到）
python -m atlas_dataplatform sources register
                                         登记业务库，内容从标准输入读（JSON 数组，每项
                                         {code, host, port, database, account, password}）

★ 密码一律从标准输入读，不放命令行参数：参数在进程列表、K8s 审计日志里都看得到。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_lifecycle import serve as run_server

from .settings import PlatformSettings, get_settings

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)


def _port() -> int:
    """★ 不用 ATLAS_DATAPLATFORM_PORT：Service 名 atlas-dataplatform 会让 kubelet 注入同名变量。"""
    raw = os.environ.get("ATLAS_DATAPLATFORM_HTTP_PORT", "").strip()
    return int(raw) if raw.isdigit() else 8140


def _host() -> str:
    return os.environ.get("ATLAS_DATAPLATFORM_HOST", "0.0.0.0")


def serve() -> None:
    from .api.app import create_app

    SCHEMA.require_current(get_settings().database_url)
    run_server(create_app(), host=_host(), port=_port())


def worker() -> None:
    from .api.worker import create_worker_app

    SCHEMA.require_current(get_settings().database_url)
    run_server(create_worker_app(), host=_host(), port=_port())


def migrate(revision: str = "head") -> None:
    """本服务的表，和嵌在同一个库里的公共库的表（运营接口、应用配置）。"""
    SCHEMA.migrate(get_settings().database_url, revision)


async def _bootstrap(
    settings: PlatformSettings, root_password: str, nodes: list[str], rotate: bool
) -> None:
    from .warehouse.roles import bootstrap, join_nodes
    from .wiring import DataPlatform

    where = settings.warehouse_host, settings.warehouse_port
    dp = DataPlatform.build(settings)
    try:
        for node in await join_nodes(*where, root_password, nodes):
            print(f"登记了计算节点 {node}")
        if await dp.accounts.saved() and not rotate:
            print("分析库已经初始化过")
            return
        accounts = await bootstrap(*where, root_password)
        await dp.accounts.save(accounts)
    finally:
        await dp.aclose()
    print(f"分析库初始化好了，{len(accounts)} 个平台账号已加密存好")


async def _list_sources(settings: PlatformSettings) -> None:
    from .wiring import DataPlatform

    dp = DataPlatform.build(settings)
    try:
        rows = await dp.catalog.sources()
    finally:
        await dp.aclose()
    out = [{"code": r.code, "status": r.status, "reason": r.status_reason} for r in rows]
    print(json.dumps(out, ensure_ascii=False))


async def _register(settings: PlatformSettings, items: list[dict[str, object]]) -> None:
    from .catalog import SourceSpec
    from .wiring import DataPlatform

    dp = DataPlatform.build(settings)
    try:
        await dp.catalog.load_repo()
        # 逐个：业务库只有几个，每个先试读再存
        for item in items:
            spec = SourceSpec(**item)  # type: ignore[arg-type]
            await dp.catalog.register_source(spec)
            print(f"登记好了 {spec.code}")
    finally:
        await dp.aclose()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    # 执行器每几秒问一次 Pod 的状态，逐条打出来会把正事淹掉
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(prog="python -m atlas_dataplatform")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("worker")
    sub.add_parser("migrate")
    boot = sub.add_parser("bootstrap", help="初始化分析库；root 密码从标准输入读")
    boot.add_argument("--compute-node", action="append", default=[], metavar="主机名:心跳端口")
    boot.add_argument("--rotate", action="store_true", help="初始化过了也换一遍平台账号的密码")
    src = sub.add_parser("sources", help="业务库；register 的内容从标准输入读（JSON 数组）")
    src.add_argument("action", choices=["list", "register"])
    pr = sub.add_parser("params", help="系统参数：list 列出声明；seed 写部署时的初始值")
    pr.add_argument("action", choices=["list", "seed"])
    pr.add_argument("file", nargs="?", help="seed 的初始值文件（JSON {key: 值}；- 表示标准输入）")
    args = parser.parse_args(argv)
    settings = get_settings()
    if args.command == "migrate":
        migrate()
        return 0
    if args.command == "params":
        from .params import CONFIG_KEYS

        return atlas_appconfig.params_command(
            args.action,
            settings_cls=PlatformSettings,
            database_url=settings.database_url,
            keys=CONFIG_KEYS,
            file=args.file,
        )
    # 其余的都要用库里的系统参数：先读一次
    atlas_appconfig.preload(settings, settings.database_url)
    if args.command == "bootstrap":
        password = sys.stdin.readline().strip()
        if not password:
            parser.error("root 密码从标准输入读，现在是空的")
        asyncio.run(_bootstrap(settings, password, args.compute_node, args.rotate))
    elif args.command == "sources" and args.action == "list":
        asyncio.run(_list_sources(settings))
    elif args.command == "sources":
        asyncio.run(_register(settings, json.load(sys.stdin)))
    elif args.command == "serve":
        serve()
    else:
        worker()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
