"""凭据组件（c4-model/agent/credentials/code-credentials.html）：智能体在沙箱里用的、要取回原文的凭据。

三个领域：

    出站凭据档案（grants.py、profiles.py）  平台级的 HTTPS 令牌：发往哪些主机、按什么方式注入
        （basic、bearer、api_key）、谁能用。会话建的时候选档案（这时校验一次），之后每轮由 CLI
        运行时再解析一次，交给会话 Pod，由基座写进 egress 的 Credential Vault。令牌不进 Pod。
    SSH 密钥（ssh/）  权限主体（人或数字员工）自己的 SSH 密钥：平台生成，私钥交 KMS 加密保管，
        新建时核对主机。用户自助管理（我的凭据、智能体的凭据）
    下发（delivery.py）  每轮把主体启用的 SSH 密钥排成私密文件交给沙箱写进家目录，并交出工具输出的
        打码规则

★ 包本身只导出档案那一组：SSH 密钥和下发要连库、连 KMS，用到时从子模块导入。
"""

from .grants import CredentialDenied, CredentialGrants, CredentialProfileStore, ProfileInfo
from .profiles import (
    AuthKind,
    CredentialProfile,
    CredentialSet,
    CredentialSubject,
    GitAuthor,
    GrantRule,
)

__all__ = [
    "AuthKind",
    "CredentialDenied",
    "CredentialGrants",
    "CredentialProfile",
    "CredentialProfileStore",
    "CredentialSet",
    "CredentialSubject",
    "GitAuthor",
    "GrantRule",
    "ProfileInfo",
]
