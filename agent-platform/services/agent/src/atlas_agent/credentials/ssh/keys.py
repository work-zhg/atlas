"""KeyPairGenerator（领域服务）、HostKeyScanner（防腐层）。

    KeyPairGenerator.generate(comment)   一对 ed25519，不设口令：私钥 OpenSSH 格式（PEM 外壳），
                                         公钥一行带注释 atlas-<密钥编号前 8 位>
    HostKeyScanner.scan(endpoint)        连到主机只做 SSH 握手，取回它的主机公钥（不登录）

★ 取主机公钥用系统的 ssh-keyscan（镜像里装 openssh-client）：它按每种类型各握手一次，握手里主机要
  用私钥签名，没有私钥的冒充者给不出真主机的公钥；输出直接是 known_hosts 格式。
★ 连不上、超时、不是 SSH 都当作「核对不了」报给用户，不当成主机没有公钥。
"""

from __future__ import annotations

import asyncio
import logging

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import SecretStr

from .values import HostKeys, HostUnreachable, KeyPair, SshEndpoint, fingerprint_of

__all__ = ["HostKeyScanner", "KeyPairGenerator"]

logger = logging.getLogger(__name__)


class KeyPairGenerator:
    def generate(self, comment: str) -> KeyPair:
        key = Ed25519PrivateKey.generate()
        private = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption(),
        ).decode()
        public = (
            key.public_key()
            .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
            .decode()
        )
        return KeyPair(f"{public} {comment}", SecretStr(private), fingerprint_of(public.split()[1]))


class HostKeyScanner:
    """timeout_s：每次握手的时限（ssh-keyscan -T）。binary：测试里可以换成假的。"""

    def __init__(self, *, timeout_s: float = 10.0, binary: str = "ssh-keyscan") -> None:
        self._timeout = timeout_s
        self._binary = binary

    async def scan(self, endpoint: SshEndpoint) -> HostKeys:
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
                endpoint.host,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            # 部署问题（镜像没装 openssh-client）：用户处理不了，原因进日志
            logger.error("服务端找不到 %s，取不了主机公钥", self._binary)
            raise HostUnreachable("系统暂时核对不了主机，请稍后再试") from exc
        try:
            # 三种类型各握手一次，每次最多 seconds 秒
            out, err = await asyncio.wait_for(proc.communicate(), timeout=seconds * 3 + 5)
        except TimeoutError as exc:
            proc.kill()
            raise HostUnreachable(f"连 {endpoint} 超时，核对不了主机") from exc
        lines = [x for x in out.decode(errors="replace").splitlines() if not x.startswith("#")]
        keys = HostKeys.parse(endpoint, lines)
        if not keys.lines:
            logger.info("取 %s 的主机公钥失败：%s", endpoint, err.decode(errors="replace")[-300:])
            raise HostUnreachable(
                f"连不上 {endpoint} 的 SSH 服务，核对不了主机"
                "（检查主机名、端口，以及平台能不能访问它）"
            )
        return keys
