from __future__ import annotations

import asyncio
import logging

from atlas_netguard import (
    LOCAL_NETWORKS,
    AddressBlocked,
    AddressGuard,
    AddressPolicy,
    AddressUnresolvable,
)

from .values import HostKeys, HostUnreachable, SshEndpoint

_PUBLIC = AddressGuard(AddressPolicy.of(public_only=True))
_INSTANCE = AddressGuard(AddressPolicy.of(public_only=False, denied=LOCAL_NETWORKS))

__all__ = ["HostKeyScanner"]

logger = logging.getLogger(__name__)


class HostKeyScanner:
    def __init__(self, *, timeout_s: float = 10.0, binary: str = "ssh-keyscan") -> None:
        self._timeout = timeout_s
        self._binary = binary

    async def scan(self, endpoint: SshEndpoint, *, allow_private: bool = False) -> HostKeys:
        address = await self._address(endpoint, allow_private=allow_private)
        seconds = max(1, int(self._timeout))
        try:
            proc = await asyncio.create_subprocess_exec(
                self._binary,
                "-T",
                str(seconds),
                "-p",
                str(endpoint.port),
                "-t",
                "ed25519,ecdsa,rsa",
                "--",
                address,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            logger.error("服务端找不到 %s，取不了主机公钥", self._binary)
            raise HostUnreachable("系统暂时连不上这台主机，请稍后再试") from exc
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=seconds * 3 + 5)
        except TimeoutError as exc:
            proc.kill()
            raise HostUnreachable(f"连 {endpoint} 超时") from exc
        lines = [x for x in out.decode(errors="replace").splitlines() if not x.startswith("#")]
        keys = HostKeys.of(endpoint, lines)
        if keys.empty():
            logger.info("取 %s 的主机公钥失败：%s", endpoint, err.decode(errors="replace")[-300:])
            raise HostUnreachable(
                f"连不上 {endpoint} 的 SSH 服务。检查地址；端口不是 22 的写成 {endpoint.host}:端口"
            )
        return keys

    async def _address(self, endpoint: SshEndpoint, *, allow_private: bool) -> str:
        guard = _INSTANCE if allow_private else _PUBLIC
        try:
            return str(await guard.pinned(endpoint.host, endpoint.port))
        except AddressUnresolvable as exc:
            raise HostUnreachable(f"找不到主机 {endpoint.host}") from exc
        except AddressBlocked as exc:
            raise HostUnreachable(
                f"{endpoint.host} 是内网地址：只能连公网上的主机。"
                "公司内网的代码仓库请找管理员接入代码仓库"
            ) from exc
