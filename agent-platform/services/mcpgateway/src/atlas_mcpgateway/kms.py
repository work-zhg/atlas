from __future__ import annotations

from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind

from .access.identity import outbound_headers
from .errors import Unavailable
from .i18n import t
from .settings import GatewaySettings

__all__ = ["CLIENT_KEY", "UPSTREAM_KEY", "kms_client", "seal"]

UPSTREAM_KEY = "mcp.upstream"
CLIENT_KEY = "mcp.client-key"


def kms_client(settings: GatewaySettings) -> KmsClient:
    return KmsClient.http(settings.kms_url, caller=settings.uc_app_code, headers=outbound_headers)


async def seal(kms: KmsClient, code: str, secret: str) -> str:
    try:
        return await kms.encrypt(code, secret)
    except KmsError as exc:
        if exc.kind is KmsErrorKind.UNAVAILABLE:
            raise Unavailable(t("kms.saveLater"), code="KMS_UNAVAILABLE") from exc
        raise Unavailable(t("kms.encryptFailed", exc=exc), code="KMS_REJECTED") from exc
