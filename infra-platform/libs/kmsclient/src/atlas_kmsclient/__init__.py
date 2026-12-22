"""KMS 客户端库（c4-model/kms/code-client.html）：应用不直接拼 HTTP 请求，引用这个库。

    kms = KmsClient.http(base_url, caller="mcp-gateway")   # 生产
    kms = KmsClient(LocalKms())                             # 测试：不连 KMS

    encrypt(编码, 明文) -> 一行密文          存之前
    decrypt(密文) -> SecretStr               用之前；缓存 5 分钟，KMS 不可用时用旧值
    decrypt_many(几条密文)                   有几条要解时用它：一次请求，逐条给结果
    rewrap(密文) -> 主版本的密文             轮换后换新（RewrapJob 分批做）
    seal(编码, 数据) / open(数据)            超过 32 KB 的数据，数据密钥在本地加解密

失败一律是 KmsError，按 kind 处理：UNAVAILABLE（KMS 连不上）、DENIED（没授权、版本停用）、
DECRYPT_FAILED（密文被改过）、INVALID（请求不对）。
"""

from .api import HttpKmsApi, KmsApi
from .client import KmsClient, SecretCache
from .errors import KmsError, KmsErrorKind
from .local import LocalKms
from .rewrap import RewrapJob
from .sealed import SealedBlob

__all__ = [
    "HttpKmsApi",
    "KmsApi",
    "KmsClient",
    "KmsError",
    "KmsErrorKind",
    "LocalKms",
    "RewrapJob",
    "SealedBlob",
    "SecretCache",
]
