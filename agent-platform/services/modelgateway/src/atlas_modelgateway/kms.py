"""账号密钥、客户端 Key 原文交 KMS 加解密（c4-model/kms/design-kms.html 接入 4）。

    密钥               加密、换新        解密
    model.account      model-gateway     llm（模型网关）、model-gateway（测试连接、查余额）
    model.client-key   model-gateway     model-gateway（应用来取 Key）

    model-gateway 是管理平台和命令行（应用编码），llm 是模型网关进程。

    secrets = ModelSecrets.connect(settings, caller=settings.uc_app_code)
    row.secret_kms = await secrets.seal_account("sk-…")
    ref = AccountRef(..., secret=secrets.account(row))     # 发请求时才解：await ref.secret.reveal()

★ 解密走客户端库：明文在进程内存里缓存 5 分钟，KMS 不可用时用旧值。从密钥上去掉调用方、停用版本，
  最多晚 5 分钟生效 —— 所以配置快照里只放密文，不放解出来的明文。
★ 迁移期间：新列 secret_kms 为空才读旧列（按列判断）。旧列由命令行 kms-migrate 搬到新列；
  下个版本删旧列、crypto.py 和主密钥。
★ 测试里换成客户端库的 LocalKms（conftest 替换 kms_client），不连 KMS。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind

from .auth import outbound_headers
from .crypto import SecretCipher
from .db.models import GwAccount, GwApiKey
from .errors import Unavailable
from .settings import GatewaySettings
from .shared.kernel import PlainSecret, Secret, SecretUnavailable

__all__ = ["ACCOUNT_KEY", "CLIENT_KEY", "KmsSecret", "ModelSecrets", "kms_client"]

logger = logging.getLogger(__name__)

#: KMS 里的密钥编码：一个用途一把
ACCOUNT_KEY = "model.account"
CLIENT_KEY = "model.client-key"


def kms_client(settings: GatewaySettings, *, caller: str) -> KmsClient:
    """连集群里的 KMS。caller 是出站写的 X-Caller-App。

    透传当前的租户和操作人（X-Tenant-Id、X-Uid）：只进 KMS 的审计，不影响授权。
    """
    return KmsClient.http(settings.kms_url, caller=caller, headers=outbound_headers)


@dataclass(frozen=True, eq=False)
class KmsSecret:
    """账号密钥的 KMS 密文：发请求的那一刻才解。"""

    kms: KmsClient = field(repr=False)
    ciphertext: str = field(repr=False)

    async def reveal(self) -> str:
        try:
            return (await self.kms.decrypt(self.ciphertext)).get_secret_value()
        except KmsError as exc:
            raise SecretUnavailable(f"账号密钥取不到：{exc}") from exc


class ModelSecrets:
    def __init__(self, kms: KmsClient, legacy: SecretCipher | None = None) -> None:
        self.kms = kms
        #: 旧列的主密钥：只在迁移期间读旧列
        self.legacy = legacy or SecretCipher([])

    @classmethod
    def connect(cls, settings: GatewaySettings, *, caller: str) -> ModelSecrets:
        return cls(kms_client(settings, caller=caller), SecretCipher(settings.master_keys()))

    async def aclose(self) -> None:
        await self.kms.aclose()

    # ── 账号密钥 ───────────────────────────────────────────────────────

    async def seal_account(self, secret: str) -> str:
        return await self._encrypt(ACCOUNT_KEY, secret)

    def account(self, row: GwAccount) -> Secret:
        """发请求用的密钥。旧列解不开抛 CipherError（主密钥不对）。"""
        if row.secret_kms:
            return KmsSecret(self.kms, row.secret_kms)
        if row.secret_cipher:
            return PlainSecret(self.legacy.decrypt(row.secret_cipher))
        return PlainSecret("")

    # ── 客户端 Key 原文 ────────────────────────────────────────────────

    async def seal_client_key(self, secret: str) -> str:
        return await self._encrypt(CLIENT_KEY, secret)

    async def client_key(self, key: GwApiKey) -> str | None:
        """应用来取的原文。KMS 连不上 → 503；被拒、解不开 → None（记错误日志）。"""
        if key.secret_kms:
            try:
                return (await self.kms.decrypt(key.secret_kms)).get_secret_value()
            except KmsError as exc:
                if exc.kind is KmsErrorKind.UNAVAILABLE:
                    raise Unavailable("密钥管理服务暂不可用", code="KMS_UNAVAILABLE") from exc
                logger.error("客户端 Key %s 的原文解不开：%s", key.uuid, exc)
                return None
        if key.secret:
            return self.legacy_client_key(key.secret)
        return None

    def legacy_client_key(self, stored: str) -> str:
        """旧列里的原文：本地加密的（v1:…），更早的是明文。解不开抛 CipherError。"""
        return self.legacy.decrypt(stored) if stored.startswith("v1:") else stored

    async def _encrypt(self, code: str, secret: str) -> str:
        try:
            return await self.kms.encrypt(code, secret)
        except KmsError as exc:
            if exc.kind is KmsErrorKind.UNAVAILABLE:
                raise Unavailable(
                    "密钥管理服务暂不可用，稍后再保存", code="KMS_UNAVAILABLE"
                ) from exc
            raise Unavailable(f"密钥管理服务没能加密：{exc}", code="KMS_REJECTED") from exc
