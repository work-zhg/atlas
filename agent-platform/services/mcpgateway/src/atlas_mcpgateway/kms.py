"""上游凭据、智能体 Key 原文交 KMS 加解密（c4-model/kms/design-kms.html 接入 4）。

    密钥             存什么                                     调用方（都是 mcp-gateway）
    mcp.upstream     服务的上游凭据（Token、密码、私钥 …）        加密、解密、换新
    mcp.client-key   智能体 Key 的原文（Atlas 来取）             加密、解密、换新

    上游凭据   服务目录保存时经 UpstreamGateway.seal 加密；调上游的那一刻 UpstreamGateway 才解
    Key 原文   ApiKeys 申请、重置时加密；应用来取时解。认 Key 只看摘要，不用 KMS

★ 解密走客户端库：明文在进程内存里缓存 5 分钟，KMS 不可用时用旧值。
★ 迁移期间新列为空才读旧列（按列判断）；命令行 kms-migrate 把旧列搬到新列，下个版本删旧列。
★ 测试里换成客户端库的 LocalKms（conftest 替换 kms_client），不连 KMS。
"""

from __future__ import annotations

from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind

from .access.identity import outbound_headers
from .errors import Unavailable
from .settings import GatewaySettings

__all__ = ["CLIENT_KEY", "UPSTREAM_KEY", "kms_client", "seal"]

#: KMS 里的密钥编码：一个用途一把
UPSTREAM_KEY = "mcp.upstream"
CLIENT_KEY = "mcp.client-key"


def kms_client(settings: GatewaySettings) -> KmsClient:
    """连集群里的 KMS（X-Caller-App = 本服务的应用编码）。透传租户、操作人：只进 KMS 的审计。"""
    return KmsClient.http(settings.kms_url, caller=settings.uc_app_code, headers=outbound_headers)


async def seal(kms: KmsClient, code: str, secret: str) -> str:
    """加密要存库的机密 → 一行密文。KMS 不可用、拒绝 → 503（管理端稍后再保存）。"""
    try:
        return await kms.encrypt(code, secret)
    except KmsError as exc:
        if exc.kind is KmsErrorKind.UNAVAILABLE:
            raise Unavailable("密钥管理服务暂不可用，稍后再保存", code="KMS_UNAVAILABLE") from exc
        raise Unavailable(f"密钥管理服务没能加密：{exc}", code="KMS_REJECTED") from exc
