"""知识库服务的入口。

python -m atlas_knowledge serve [--workers N]
                                     起 HTTP 服务（默认 :8050，N 个进程）
python -m atlas_knowledge worker     起 Celery worker（队列 dataset、dataset_bulk）
python -m atlas_knowledge migrate    升级知识库库到最新
python -m atlas_knowledge sync-doc-ok
                                     修数据：按库里的文档状态重写向量库的 doc_ok（去掉审核后跑一次）
python -m atlas_knowledge backfill-keywords
                                     修数据：给老的 point 补上加权重排的关键词（只补缺的，可重跑）
python -m atlas_knowledge params list | params seed 文件.json
                                     系统参数（settings.py 的 param 字段和其余系统参数）：列出声明；
                                     部署时写初始值（只写还没覆盖的，运营改过的不动）
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path

from .logs import configure_logging
from .settings import get_settings

logger = logging.getLogger("atlas_knowledge")

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _port() -> int:
    """★ 不用 ATLAS_KNOWLEDGE_PORT：Service 名叫 atlas-knowledge 时 kubelet 会注入同名遗留变量。"""
    raw = os.environ.get("ATLAS_KB_HTTP_PORT", "").strip()
    return int(raw) if raw.isdigit() else 8050


def serve(workers: int = 1) -> None:
    """workers > 1：多进程（uvicorn 要按导入路径加载应用）。

    ★ 单进程时检索吞吐卡在一个事件循环上（多知识集压测 2026-12-15：查整个知识集约 9.5 rps 到顶，
      整机还有一半 CPU）。各进程各跑一份定时任务，任务本身按多副本设计（jobs.py）。
    """
    import uvicorn

    uvicorn.run(
        "atlas_knowledge.api.app:app_factory",
        factory=True,
        host=os.environ.get("ATLAS_KB_HOST", "0.0.0.0"),
        port=_port(),
        workers=workers,
        timeout_keep_alive=get_settings().http_keep_alive_s,
    )


def worker(concurrency: int | None, queues: str) -> None:
    import multiprocessing

    # ★ 子进程不是 fork 出来的（macOS 默认 spawn；Python 3.14 起 Linux 默认 forkserver）时，
    #   Celery 的 fast_trace 优化没有初始化，任务一进来就 "not enough values to unpack"。
    #   这个变量让子进程按「重新执行过」的路径初始化。
    if multiprocessing.get_start_method() != "fork":
        os.environ.setdefault("FORKED_BY_MULTIPROCESSING", "1")

    from .tasks.celery_app import celery_app

    argv = ["worker", "--pool=prefork", f"--queues={queues}", "--loglevel=INFO"]
    if concurrency:
        argv.append(f"--concurrency={concurrency}")
    celery_app.worker_main(argv)


def migrate(revision: str = "head") -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    command.upgrade(cfg, revision)
    asyncio.run(_upgrade_opsapi())


async def _upgrade_opsapi() -> None:
    """嵌入的公共库的表：运营接口库（只剩版本表）、应用配置（系统参数）；各自的版本表。"""
    from atlas_appconfig import upgrade as upgrade_appconfig
    from atlas_opsapi import upgrade
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(upgrade)
            await conn.run_sync(upgrade_appconfig)
    finally:
        await engine.dispose()


def sync_doc_ok() -> None:
    """修数据（document/doc_ok_sync.py）：按库里的文档状态重写向量库的 doc_ok。"""
    from .db.session import get_sessionmaker
    from .document.doc_ok_sync import sync_doc_ok as sync
    from .runtime import build_runtime

    async def run() -> int:
        rt = build_runtime(get_settings())
        try:
            return await sync(rt, get_sessionmaker())
        finally:
            await rt.aclose()

    logger.info("已按库里的文档状态重写 %d 个知识库的 doc_ok", asyncio.run(run()))


def backfill_keywords() -> None:
    """修数据（index/keyword_backfill.py）：给老的 point 补上加权重排的关键词。"""
    from .db.session import get_sessionmaker
    from .index.keyword_backfill import backfill_keywords as backfill
    from .runtime import build_runtime

    async def run() -> int:
        rt = build_runtime(get_settings())
        try:
            return await backfill(rt, get_sessionmaker())
        finally:
            await rt.aclose()

    logger.info("已给 %d 个知识库的 point 补上加权重排关键词", asyncio.run(run()))


def params(action: str, file: str | None) -> int:
    from atlas_appconfig import params_command

    from .ops.capacity import CONFIG_KEYS
    from .settings import KnowledgeSettings

    return params_command(
        action,
        settings_cls=KnowledgeSettings,
        database_url=get_settings().database_url,
        keys=CONFIG_KEYS,
        file=file,
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m atlas_knowledge")
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--workers", type=int, default=1, help="HTTP 进程数")
    sub.add_parser("migrate")
    w = sub.add_parser("worker")
    w.add_argument("--concurrency", type=int, default=None)
    w.add_argument("--queues", default="dataset,dataset_bulk")
    sub.add_parser("sync-doc-ok", help="按库里的文档状态重写向量库的 doc_ok（去掉审核后跑一次）")
    sub.add_parser("backfill-keywords", help="给老的 point 补上加权重排的关键词（可重跑）")
    pr = sub.add_parser("params", help="系统参数：list 列出声明；seed 写部署时的初始值")
    pr.add_argument("action", choices=["list", "seed"])
    pr.add_argument("file", nargs="?", help="seed 的初始值文件（JSON {key: 值}；- 表示标准输入）")
    args = parser.parse_args()
    if args.command not in ("migrate", "params"):
        # 进程起来就用掉的系统参数（日志级别、HTTP 空闲连接……）先读一次库里的值
        from atlas_appconfig import preload

        preload(get_settings(), get_settings().database_url)
    configure_logging()
    if args.command == "params":
        raise SystemExit(params(args.action, args.file))
    if args.command == "serve":
        serve(args.workers)
    elif args.command == "migrate":
        migrate()
    elif args.command == "worker":
        worker(args.concurrency, args.queues)
    elif args.command == "sync-doc-ok":
        sync_doc_ok()
    elif args.command == "backfill-keywords":
        backfill_keywords()


if __name__ == "__main__":
    main()
