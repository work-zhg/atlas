"""知识库服务的入口。

python -m atlas_knowledge serve      起 HTTP 服务（默认 :8050）
python -m atlas_knowledge worker     起 Celery worker（队列 dataset、dataset_bulk）
python -m atlas_knowledge migrate    升级知识库库到最新
python -m atlas_knowledge sync-doc-ok
                                     修数据：按库里的文档状态重写向量库的 doc_ok（去掉审核后跑一次）
python -m atlas_knowledge backfill-keywords
                                     修数据：给老的 point 补上加权重排的关键词（只补缺的，可重跑）
python -m atlas_knowledge share-collections
                                     把已有的库搬进共用的向量表（worker 后台拷，可重跑）
python -m atlas_knowledge drop-old-collections [--yes]
                                     列出 / 删掉搬完以后不用的旧表（删了就不能切回旧版本）
python -m atlas_knowledge params | config | openapi    见 atlas_servicekit/service.py

★ 一个容器一个 HTTP 进程：检索吞吐卡在事件循环上时加副本，不在一个容器里开多个进程（指标、停机、
  内存上限都按进程才算得清）。各副本各跑一份定时任务，任务本身按多副本设计（jobs.py）。
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path
from typing import Any

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service
from atlas_tenancy import tenant_log_fields

from .ops.capacity import CONFIG_KEYS
from .settings import get_settings

logger = logging.getLogger("atlas_knowledge")

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)

service = Service(
    "knowledge",
    settings=get_settings,
    schema=SCHEMA,
    keys=lambda _: CONFIG_KEYS,
    log_fields=tenant_log_fields,
)
migrate = service.migrate


@service.server(options=lambda s: {"timeout_keep_alive": s.http_keep_alive_s})
def serve() -> Any:
    from .api.app import create_app

    return create_app(cors_origins=get_settings().cors_origins)


def _worker_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--concurrency", type=int, default=None)
    parser.add_argument("--queues", default="dataset,dataset_bulk")


@service.command("worker", help="Celery worker：入库、重建索引", args=_worker_args, resident=True)
def worker(args: argparse.Namespace) -> None:
    import multiprocessing

    # ★ 子进程不是 fork 出来的（macOS 默认 spawn；Python 3.14 起 Linux 默认 forkserver）时，
    #   Celery 的 fast_trace 优化没有初始化，任务一进来就 "not enough values to unpack"。
    #   这个变量让子进程按「重新执行过」的路径初始化。
    if multiprocessing.get_start_method() != "fork":
        # 读环境变量：名字是 Celery（billiard）定的，只能这样告诉它
        os.environ.setdefault("FORKED_BY_MULTIPROCESSING", "1")

    from .tasks.celery_app import celery_app

    argv = ["worker", "--pool=prefork", f"--queues={args.queues}", "--loglevel=INFO"]
    if args.concurrency:
        argv.append(f"--concurrency={args.concurrency}")
    celery_app.worker_main(argv)


@service.command("sync-doc-ok", help="按库里的文档状态重写向量库的 doc_ok（去掉审核后跑一次）")
def sync_doc_ok(_: argparse.Namespace) -> None:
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


@service.command("backfill-keywords", help="给老的 point 补上加权重排的关键词（可重跑）")
def backfill_keywords(_: argparse.Namespace) -> None:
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


@service.command("share-collections", help="把已有的库搬进共用的向量表（worker 后台拷，可重跑）")
def share_collections(_: argparse.Namespace) -> None:
    """搬数据（index/share.py）：给每个用着自己的表的库建一个共用表里的版本，投递给 worker。"""
    from .db.session import get_sessionmaker
    from .index.share import share_collections as share
    from .runtime import build_runtime

    async def run() -> tuple[int, int]:
        rt = build_runtime(get_settings())
        try:
            return await share(rt, get_sessionmaker())
        finally:
            await rt.aclose()

    started, failed = asyncio.run(run())
    logger.info("开始搬 %d 个知识库，由 worker 在后台拷完一个切一个；%d 个没建成", started, failed)
    if failed:
        raise SystemExit(1)


def _drop_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--yes", action="store_true", help="真的删；不带就只列出来")


@service.command("drop-old-collections", help="列出 / 删掉搬完以后不用的旧表", args=_drop_args)
def drop_old_collections(args: argparse.Namespace) -> None:
    """观察期过后清理（index/share.py）。★ 删了旧表就不能切回旧版本。"""
    from .db.session import get_sessionmaker
    from .index.share import drop_old_collections as drop
    from .runtime import build_runtime

    async def run() -> tuple[list[str], int]:
        rt = build_runtime(get_settings())
        try:
            return await drop(rt, get_sessionmaker(), execute=args.yes)
        finally:
            await rt.aclose()

    names, failed = asyncio.run(run())
    for name in names:
        logger.info("%s %s", "已删除" if args.yes else "可以删除", name)
    logger.info("共 %d 张旧表%s", len(names), "" if args.yes else "；加 --yes 才会删")
    if failed:
        logger.error("%d 个知识库没处理成，看上面的日志", failed)
        raise SystemExit(1)


if __name__ == "__main__":
    raise SystemExit(service.main())
