"""值对象 HostCredential：连实例用的凭据。原文只以 KMS 密文存，界面只看末四位、持有人和到期日。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from .host import HostInfo

__all__ = ["HostCredential"]


@dataclass(frozen=True)
class HostCredential:
    """GitLab、Gitea 是管理员令牌；GitHub 是 App 的私钥，另带 App id 和安装号。"""

    secret_kms: str = field(repr=False)
    hint: str
    expires_at: datetime | None = None
    github_app_id: int | None = None
    github_installation_id: int | None = None

    @classmethod
    def of(
        cls,
        info: HostInfo,
        *,
        secret: str,
        sealed: str,
        github_app_id: int | None = None,
        github_installation_id: int | None = None,
    ) -> HostCredential:
        """测试连接通过之后：secret 只用来取末四位，存的是 sealed。"""
        if github_app_id is not None:
            hint = f"{info.holder} · 安装 {github_installation_id}"
        else:
            hint = f"{info.holder} ••••{secret[-4:]}"
        day = info.expires_at
        return cls(
            secret_kms=sealed,
            hint=hint,
            expires_at=datetime(day.year, day.month, day.day, tzinfo=UTC) if day else None,
            github_app_id=github_app_id,
            github_installation_id=github_installation_id,
        )
