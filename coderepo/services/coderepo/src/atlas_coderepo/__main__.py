"""代码仓库的入口与运维命令（kubectl exec 进 Pod 里跑）。

python -m atlas_coderepo serve       起 HTTP 服务（默认 :8120）
python -m atlas_coderepo migrate     升级代码仓库库（本服务的两张表，再加运营接口库的迁移）
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path

from .settings import get_settings

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _port() -> int:
    """★ 不用 ATLAS_CODEREPO_PORT：Service 名 atlas-coderepo 会让 kubelet 注入同名遗留变量。"""
    raw = os.environ.get("ATLAS_CODEREPO_HTTP_PORT", "").strip()
    return int(raw) if raw.isdigit() else 8120


def serve() -> None:
    import uvicorn

    from .api.app import create_app

    uvicorn.run(create_app(), host=os.environ.get("ATLAS_CODEREPO_HOST", "0.0.0.0"), port=_port())


def migrate(revision: str = "head") -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    command.upgrade(cfg, revision)
    asyncio.run(_upgrade_opsapi())


async def _upgrade_opsapi() -> None:
    from atlas_opsapi import upgrade
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(upgrade)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="python -m atlas_coderepo")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("migrate")
    args = parser.parse_args(argv)
    if args.command == "serve":
        serve()
    else:
        migrate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
