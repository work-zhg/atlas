"""KMS 的入口与运维命令（kubectl exec 进 KMS 的 Pod 里跑，不经网络）。

python -m atlas_kms serve                  起 HTTP 服务（默认 :8110）
python -m atlas_kms migrate                升级 KMS 库（含应用配置的表）
python -m atlas_kms params list | params seed 文件.json
                                           系统参数：列出声明；部署时写初始值（只写还没覆盖的）
python -m atlas_kms bootstrap FILE|-       按清单建密钥并写上调用方（幂等，见 bootstrap.py）
python -m atlas_kms root status            根密钥：文件里有哪几把、各包着几份材料
python -m atlas_kms root rewrap            换根第 3 步：把旧根密钥包的材料都改用当前的重新包
python -m atlas_kms root new ID            生成一把新根密钥（一行 ID=base64），
                                           运维加到 Secret 文件最前面
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from .errors import KmsError
from .settings import get_settings

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _port() -> int:
    """★ 不用 ATLAS_KMS_PORT：K8s Service 会注入同名遗留变量（同用户中心的坑）。"""
    raw = os.environ.get("ATLAS_KMS_HTTP_PORT", "").strip()
    return int(raw) if raw.isdigit() else 8110


def serve() -> None:
    import uvicorn

    from .api.app import create_app

    uvicorn.run(create_app(), host=os.environ.get("ATLAS_KMS_HOST", "0.0.0.0"), port=_port())


def migrate(revision: str = "head") -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    command.upgrade(cfg, revision)
    asyncio.run(_upgrade_appconfig())


async def _upgrade_appconfig() -> None:
    """嵌入的应用配置（系统参数）的表，有自己的版本表。"""
    from atlas_appconfig import upgrade
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(upgrade)
    finally:
        await engine.dispose()


def _kms():  # type: ignore[no-untyped-def]
    from .wiring import Kms

    return Kms.build(get_settings())


def bootstrap_cmd(path: str) -> int:
    from .bootstrap import bootstrap, parse_manifest

    text = sys.stdin.read() if path == "-" else Path(path).read_text()
    manifest = parse_manifest(text)

    async def _go():  # type: ignore[no-untyped-def]
        kms = _kms()
        try:
            return await bootstrap(kms, manifest)
        finally:
            await kms.aclose()

    report = asyncio.run(_go())
    for code in report.created:
        print(f"＋ 建了密钥 {code}")
    for code, callers in report.granted.items():
        for caller, ops in callers.items():
            print(f"＋ {code} 上给 {caller} 加了 {'、'.join(ops)}")
    for code in report.unchanged:
        print(f"· {code} 已经是清单里的样子")
    return 0


def root_status() -> int:
    async def _go():  # type: ignore[no-untyped-def]
        kms = _kms()
        try:
            async with kms.sessions() as s:
                return await kms.vault(s).root_status()
        finally:
            await kms.aclose()

    for u in asyncio.run(_go()):
        flag = (
            "当前 · 包新的"
            if u.current
            else ("✗ 文件里没有它！" if u.missing else "旧的 · 只用来解")
        )
        print(f"{u.root_id:<16} {flag:<16} 包着 {u.materials} 份材料")
    return 0


def root_rewrap() -> int:
    from .audit import AuditAction, AuditLog, RequestMeta

    async def _go() -> tuple[int, str]:
        kms = _kms()
        total = 0
        try:
            while True:
                async with kms.sessions() as s:
                    n = await kms.vault(s).rewrap_root()
                    await s.commit()
                total += n
                if n == 0:
                    break
            current = kms.keyring.current().root_id
            async with kms.sessions() as s:
                AuditLog(s).record(
                    RequestMeta(
                        actor_name="运维命令 root rewrap",
                        request_id="cli-root-rewrap",
                        instance=kms.settings.instance,
                    ),
                    AuditAction.ROOT_REWRAP,
                    params={"to": current, "count": total},
                )
                await s.commit()
            return total, current
        finally:
            await kms.aclose()

    total, current = asyncio.run(_go())
    print(
        f"已把 {total} 份材料改用 {current} 重新包；"
        "根密钥页显示旧的包着 0 份后，就可以从 Secret 里去掉它"
    )
    return 0


def root_new(root_id: str) -> int:
    from .material import new_root_line

    print(new_root_line(root_id))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m atlas_kms")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("migrate")
    pr = sub.add_parser("params", help="系统参数：list 列出声明；seed 写部署时的初始值")
    pr.add_argument("action", choices=["list", "seed"])
    pr.add_argument("file", nargs="?", help="seed 的初始值文件（JSON {key: 值}；- 表示标准输入）")
    b = sub.add_parser("bootstrap", help="按清单建密钥并写上调用方（幂等）")
    b.add_argument("file", help="JSON 清单文件，- 表示从标准输入读")
    r = sub.add_parser("root", help="根密钥")
    rsub = r.add_subparsers(dest="root_command", required=True)
    rsub.add_parser("status")
    rsub.add_parser("rewrap")
    n = rsub.add_parser("new")
    n.add_argument("id", help="新根密钥的编号，例如 r3")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = _parser().parse_args(argv)
    from .material import RootKeyringError

    if args.command == "params":
        from atlas_appconfig import params_command

        from .params import CONFIG_KEYS
        from .settings import KmsSettings

        return params_command(
            args.action,
            settings_cls=KmsSettings,
            database_url=get_settings().database_url,
            keys=CONFIG_KEYS,
            file=args.file,
        )
    if args.command != "migrate":
        # 系统参数（用户中心的地址、轮换周期……）先读一次库里的值
        from atlas_appconfig import preload

        preload(get_settings(), get_settings().database_url)

    try:
        if args.command == "serve":
            serve()
            return 0
        if args.command == "migrate":
            migrate()
            return 0
        if args.command == "bootstrap":
            return bootstrap_cmd(args.file)
        if args.command == "root":
            if args.root_command == "status":
                return root_status()
            if args.root_command == "rewrap":
                return root_rewrap()
            return root_new(args.id)
    except (KmsError, RootKeyringError) as exc:
        print(f"✗ {getattr(exc, 'message', exc)}", file=sys.stderr)
        return 1
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
