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

Login = Callable[[], tuple[str, str] | None]


class _FreshCredentials(Credentials):
    def __init__(self, login: Login, now: tuple[str, str]) -> None:
        super().__init__(*now)
        self._login = login

    def get_frozen_credentials(self) -> ReadOnlyCredentials:
        now = self._login()
        if now is not None:
            self.access_key, self.secret_key = now
        return ReadOnlyCredentials(self.access_key, self.secret_key, None)


class _LoginProvider:
    METHOD = CANONICAL_NAME = "atlas-login"

    def __init__(self, login: Login, now: tuple[str, str]) -> None:
        self._login, self._now = login, now

    def load(self) -> Credentials:
        return _FreshCredentials(self._login, self._now)


@lru_cache(maxsize=1)
def _descriptions() -> Loader:
    return Loader()


def make_s3_client(
    *,
    login: Login,
    endpoint: str | None = None,
    region: str | None = None,
    addressing_style: Literal["auto", "path", "virtual"] = "auto",
) -> Any:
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
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )
