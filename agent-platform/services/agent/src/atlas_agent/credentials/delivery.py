"""凭据 · 下发领域（c4-model/agent/credentials/code-credentials-delivery.html）。

这一轮要往沙箱里放哪些私密文件、工具输出里要遮掉什么。

    CredentialDelivery.for_turn(thread)  每轮开始时调一次：由会话算出主体，取它启用的 SSH 密钥
                                         原文，排成私密文件和打码规则交出，并记下发记录
    TurnCredentials                      home（交给沙箱写进家目录）+ mask（交给运行时给工具输出
                                         打码）
    SshHomeLayout.build(materials)       ~/.ssh/atlas/ 下的私钥、config、known_hosts，和
                                         ~/.ssh/config 第一行的 Include（都写绝对路径）
    SecretMask                           私钥正文逐行比对，出现哪一行就换成「[已隐去的私钥]」
    DeliveryLog                          ssh_key_delivery：同一会话同一把同一版本一行，一小时内
                                         不重复写

★ 每轮整份覆盖，不比较差异：沙箱重建后本地目录是空的、停用和重新生成要删掉旧的、上一次写到一半，
  都在下一轮自然补齐。主体没有启用的密钥时交出空的，沙箱照样整份覆盖（等于删掉上一轮留下的）。
★ 评测档沙箱、本机 CLI 不调这里：调用方知道档位和运行位置。
★ 不管文件怎么写进沙箱（沙箱组件按 HomeSecrets 写），也不管密钥怎么来（SSH 密钥领域管）。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..db.models import SshKeyDelivery
from ..sandbox.base.execution.values import ACCOUNT_HOME, HomeSecrets, SecretFile
from .ssh.service import SshKeyService
from .ssh.values import CredentialOwner, SshMaterial

if TYPE_CHECKING:
    from atlas_kmsclient import KmsClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = [
    "PLATFORM_SSH_DIR",
    "REDACTED_KEY",
    "CredentialDelivery",
    "DeliveryLog",
    "SecretMask",
    "SshHomeLayout",
    "TurnCredentials",
]

logger = logging.getLogger(__name__)

#: 平台在家目录里独占的目录、ssh 的用户配置（都相对家目录）
PLATFORM_SSH_DIR = ".ssh/atlas"
SSH_CONFIG = ".ssh/config"
#: 工具输出里私钥的每一行换成它
REDACTED_KEY = "[已隐去的私钥]"
_CONFIG_HEADER = (
    "# 由 Atlas 平台生成，每轮整份覆盖，改了会被冲掉。自己的主机请配在 ~/.ssh/config 里"
)
#: 比对的最短行长：私钥正文每行 70 个字符，最后一行可能很短，短到会误伤正常输出的不比
_MIN_LINE = 16


@dataclass(frozen=True)
class SecretMask:
    """工具输出打码：只按本轮下发的私钥原文比对，不按「像不像私钥」猜，不会误伤正常输出。

    拦得住「不小心打印出来」（只打印了几行、加了行号、被转成 JSON 字符串也行），拦不住有意外传
    （先编码再发出去）。
    """

    _lines: frozenset[str] = frozenset()

    @classmethod
    def of(cls, materials: Sequence[SshMaterial]) -> SecretMask:
        lines: set[str] = set()
        for m in materials:
            for line in m.private.get_secret_value().splitlines():
                line = line.strip()
                if len(line) >= _MIN_LINE and not line.startswith("-----"):
                    lines.add(line)
        return cls(frozenset(lines))

    def empty(self) -> bool:
        return not self._lines

    def redact(self, text: str) -> str:
        if not self._lines or not text:
            return text
        for line in self._lines:
            if line in text:
                text = text.replace(line, REDACTED_KEY)
        return text


class SshHomeLayout:
    """把几把密钥排成 ~/.ssh/atlas/ 下的文件。

    config 里每台主机一段（按主机 + 端口匹配）：用哪把私钥、只用这一把、用平台的 known_hosts、严格
    校验主机。别的主机不受影响（按 ssh 的默认行为走），智能体自己在 ~/.ssh 里放的东西也不动。

    ★ 按端口匹配用 Match exec "test %p = 端口"：ssh 的 Host 只看主机名，同一台主机两个端口各一把时
      会把两把都拿出来试（第一把登录成功但没有项目权限时不会换第二把）。exec 只在主机名对上时才跑。
    ★ Include、IdentityFile、UserKnownHostsFile 一律写绝对路径（home = 沙箱用户在 passwd 里的
      家目录，沙箱照它写）：OpenSSH 10 读 ~/.ssh/config 用 passwd 里的家目录，相对路径的 Include
      却按 $HOME 找。会话 Pod 的 HOME 是 /tmp/home，写成 Include atlas/config 时平台的配置整段
      不生效（日本服务器实测：主机校验失败）。
    """

    @staticmethod
    def build(materials: Sequence[SshMaterial], *, home: str = ACCOUNT_HOME) -> HomeSecrets:
        if not materials:
            return HomeSecrets(PLATFORM_SSH_DIR)
        base = f"{home.rstrip('/')}/{PLATFORM_SSH_DIR}"
        files: list[SecretFile] = []
        config = [_CONFIG_HEADER]
        known: list[str] = []
        for m in materials:
            name = f"key-{m.key_uuid.hex[:12]}"
            private = m.private.get_secret_value()
            if not private.endswith("\n"):
                private += "\n"  # ssh 读私钥要求以换行结尾
            files.append(SecretFile(name, SecretStr(private), 600))
            config.append(
                f'Match host {m.endpoint.host} exec "test %p = {m.endpoint.port}"\n'
                f"  IdentityFile {base}/{name}\n"
                "  IdentitiesOnly yes\n"
                f"  UserKnownHostsFile {base}/known_hosts\n"
                "  StrictHostKeyChecking yes"
            )
            known.extend(m.host_keys.lines)
        files.append(SecretFile("config", SecretStr("\n\n".join(config) + "\n"), 600))
        files.append(SecretFile("known_hosts", SecretStr("\n".join(known) + "\n"), 644))
        return HomeSecrets(
            PLATFORM_SSH_DIR, tuple(files), include=(SSH_CONFIG, f"Include {base}/config")
        )


@dataclass(frozen=True)
class TurnCredentials:
    """一轮要用的私密凭据。只在这一轮的内存里，不落库、不进事件。"""

    home: HomeSecrets = field(default_factory=lambda: HomeSecrets(PLATFORM_SSH_DIR))
    mask: SecretMask = field(default_factory=SecretMask)

    def empty(self) -> bool:
        return self.home.empty()

    def redactor(self) -> Any:
        """交给运行时的打码函数；没有要遮的返回 None（不装）。"""
        return None if self.mask.empty() else self.mask.redact


class DeliveryLog:
    """ssh_key_delivery 的读写。页面上的「最近下发」和出事后查「哪些会话可能拿到过」都查它。"""

    #: 同一行多久内不重复更新 last_at
    THROTTLE = timedelta(hours=1)

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def touch(
        self,
        materials: Sequence[SshMaterial],
        owner_uuid: UUID,
        thread_uuid: UUID,
        *,
        now: datetime | None = None,
    ) -> None:
        now = now or datetime.now(UTC)
        for m in materials:
            row = (
                await self._session.execute(
                    select(SshKeyDelivery).where(
                        SshKeyDelivery.key_uuid == m.key_uuid,
                        SshKeyDelivery.key_version == m.version,
                        SshKeyDelivery.thread_uuid == thread_uuid,
                    )
                )
            ).scalar_one_or_none()
            if row is not None:
                if now - row.last_at >= self.THROTTLE:
                    row.last_at = now
                continue
            try:
                async with self._session.begin_nested():
                    self._session.add(
                        SshKeyDelivery(
                            key_uuid=m.key_uuid,
                            key_version=m.version,
                            owner_uuid=owner_uuid,
                            thread_uuid=thread_uuid,
                            first_at=now,
                            last_at=now,
                        )
                    )
            except IntegrityError:
                pass  # 同一会话的另一轮刚记了这一行

    async def last_of(self, key_uuids: Sequence[UUID]) -> dict[UUID, datetime]:
        """每把密钥最近一次下发的时间（任何版本、任何会话）。"""
        if not key_uuids:
            return {}
        rows = await self._session.execute(
            select(SshKeyDelivery.key_uuid, func.max(SshKeyDelivery.last_at))
            .where(SshKeyDelivery.key_uuid.in_(list(key_uuids)))
            .group_by(SshKeyDelivery.key_uuid)
        )
        return {k: at for k, at in rows.tuples()}

    async def of_key(self, key_uuid: UUID, *, limit: int = 50) -> list[SshKeyDelivery]:
        stmt = (
            select(SshKeyDelivery)
            .where(SshKeyDelivery.key_uuid == key_uuid)
            .order_by(SshKeyDelivery.last_at.desc())
            .limit(limit)
        )
        return list((await self._session.scalars(stmt)).all())


class CredentialDelivery:
    """sessions：每轮自己开一个短事务读密钥、记下发。kms 不给就用进程里那一份。"""

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], *, kms: KmsClient | None = None
    ) -> None:
        self._sessions = sessions
        self._kms = kms

    async def for_turn(self, thread: Any) -> TurnCredentials:
        """thread：这一轮所在的会话（db.models.Thread）。主体按文件主体算，子会话和根会话相同。"""
        owner = CredentialOwner.of(thread)
        async with self._sessions() as session:
            materials = await SshKeyService(session, kms=self._kms).active_materials(
                owner.subject_uuid
            )
            if materials:
                try:
                    # 记在会话树的根上：用户看得到的是它
                    await DeliveryLog(session).touch(
                        materials, owner.subject_uuid, thread.stream_thread_id
                    )
                    await session.commit()
                except Exception:
                    logger.warning("记 SSH 密钥的下发记录失败", exc_info=True)
        return TurnCredentials(SshHomeLayout.build(materials), SecretMask.of(materials))
