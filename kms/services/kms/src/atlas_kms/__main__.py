"""KMS 的入口与运维命令（kubectl exec 进 KMS 的 Pod 里跑，不经网络）。

python -m atlas_kms serve                  起 HTTP 服务（默认 :8110）
python -m atlas_kms migrate                升级 KMS 库（含应用配置的表）
python -m atlas_kms params | config | openapi    见 atlas_servicekit/service.py
python -m atlas_kms bootstrap FILE|-       按清单建密钥并写上调用方（幂等，见 bootstrap.py）
python -m atlas_kms root status            根密钥：文件里有哪几把、各包着几份材料
python -m atlas_kms root rewrap            换根第 3 步：把旧根密钥包的材料都改用当前的重新包
python -m atlas_kms root new ID            生成一把新根密钥（一行 ID=base64），
                                           运维加到 Secret 文件最前面
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

import atlas_appconfig
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service

from .params import CONFIG_KEYS
from .settings import get_settings

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA,),
)

service = Service(
    "kms",
    settings=get_settings,
    schema=SCHEMA,
    keys=lambda _: CONFIG_KEYS,
)
migrate = service.migrate


@service.server()
def serve() -> Any:
    from .api.app import create_app

    return create_app()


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


@service.command(
    "bootstrap",
    help="按清单建密钥并写上调用方（幂等）",
    args=lambda p: p.add_argument("file", help="JSON 清单文件，- 表示从标准输入读"),
)
def _bootstrap(args: argparse.Namespace) -> int:
    return bootstrap_cmd(args.file)


def _root_args(p: argparse.ArgumentParser) -> None:
    actions = p.add_subparsers(dest="action", required=True)
    actions.add_parser("status")
    actions.add_parser("rewrap")
    actions.add_parser("new").add_argument("id", help="新根密钥的编号，例如 r3")


@service.command("root", help="根密钥", args=_root_args)
def _root(args: argparse.Namespace) -> int:
    if args.action == "status":
        return root_status()
    if args.action == "rewrap":
        return root_rewrap()
    return root_new(args.id)


if __name__ == "__main__":
    raise SystemExit(service.main())
