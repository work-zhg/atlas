"""对象存储的客户端（S3 兼容：MinIO、阿里云 OSS）。

    client = make_s3_client(login=settings.oss_login, endpoint="http://minio:9000")

★ 口令每个请求现取：账号任务（infra-platform/accounts）换口令时改的是挂载的文件，换完不用重启。
★ 同步的：boto3 是同步的，调用方用 asyncio.to_thread 包。
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from typing import Any, Literal

import boto3
from botocore.config import Config
from botocore.credentials import CredentialResolver, Credentials, ReadOnlyCredentials
from botocore.loaders import Loader
from botocore.session import Session

__all__ = ["Login", "make_s3_client"]

#: 现在该用哪个账号：账号、口令。没有就返回 None，按 boto3 自己的规矩找（环境变量、云主机的角色）
Login = Callable[[], tuple[str, str] | None]


class _FreshCredentials(Credentials):
    """botocore 每签一个请求都来要一次。"""

    def __init__(self, login: Login, now: tuple[str, str]) -> None:
        super().__init__(*now)
        self._login = login

    def get_frozen_credentials(self) -> ReadOnlyCredentials:
        now = self._login()
        if now is not None:
            self.access_key, self.secret_key = now
        return ReadOnlyCredentials(self.access_key, self.secret_key, None)


class _LoginProvider:
    """botocore 找账号的地方：它依次问每一个，这里只有一个。"""

    METHOD = CANONICAL_NAME = "atlas-login"

    def __init__(self, login: Login, now: tuple[str, str]) -> None:
        self._login, self._now = login, now

    def load(self) -> Credentials:
        return _FreshCredentials(self._login, self._now)


@lru_cache(maxsize=1)
def _descriptions() -> Loader:
    """S3 接口的描述文件有几 MB，全进程只读一次。"""
    return Loader()


def make_s3_client(
    *,
    login: Login,
    endpoint: str | None = None,
    region: str | None = None,
    addressing_style: Literal["auto", "path", "virtual"] = "auto",
) -> Any:
    """addressing_style：MinIO 等自建服务常用 path；阿里云 OSS、AWS 用 virtual。"""
    session = Session()
    session.register_component("data_loader", _descriptions())
    now = login()
    if now is not None:
        session.register_component(
            "credential_provider", CredentialResolver([_LoginProvider(login, now)])
        )
    return boto3.Session(botocore_session=session).client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        config=Config(
            s3={"addressing_style": addressing_style},
            # ★ 必须关掉默认的上传校验和（botocore 1.36 起默认开）：阿里云 OSS、GCS 的兼容层不认，
            #   报的却是 SignatureDoesNotMatch，看着像口令错了。moto 不校验签名，测试里看不出来
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )
