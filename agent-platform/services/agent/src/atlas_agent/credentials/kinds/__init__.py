"""凭据 · 类型领域（c4-model/agent/credentials/code-credentials-kinds.html）。

「用户填进来的这一份是不是合格的某种凭据」：每种类型一个规则（rules.py），校验、拆成公开信息和
原文、算出占的槽，并说明它到沙箱的方式。纯计算：不查库、不连网、不调 KMS。

    CredentialKinds   唯一入口：validate · generate_ssh · inspect_ssh · delivery_of
    openssh.py        OpenSshPrivateKey（认私钥）、KeyPairGenerator（ed25519）
    values.py         CredentialKind、DeliveryRoute、Slot、Draft、Current、Validated
"""

from __future__ import annotations

from pydantic import SecretStr

from ..sites.values import Site
from .openssh import KeyPairGenerator, OpenSshPrivateKey, PassphraseRequired, PrivateKeyRejected
from .rules import RULES, InvalidCredential, SshKeyRule, guess_secret, normalize_path
from .values import CredentialKind, Current, DeliveryRoute, Draft, Slot, Validated

__all__ = [
    "CredentialKind",
    "CredentialKinds",
    "Current",
    "DeliveryRoute",
    "Draft",
    "InvalidCredential",
    "KeyPairGenerator",
    "OpenSshPrivateKey",
    "PassphraseRequired",
    "PrivateKeyRejected",
    "Slot",
    "Validated",
    "guess_secret",
    "normalize_path",
]


class CredentialKinds:
    """generator：测试里可以换成固定的。"""

    def __init__(self, generator: KeyPairGenerator | None = None) -> None:
        self._generator = generator or KeyPairGenerator()

    def validate(
        self, kind: CredentialKind, draft: Draft, current: Current | None = None
    ) -> Validated:
        """不合格抛 InvalidCredential / PrivateKeyRejected（原因说得清）。"""
        return RULES[kind].validate(draft, current)

    def generate_ssh(
        self, sites: tuple[Site, ...], comment: str, *, name: str | None = None
    ) -> Validated:
        """平台生成：ed25519、不设口令，公钥备注「Atlas · 主体名」。"""
        key = self._generator.generate(comment)
        rule = RULES[CredentialKind.SSH]
        assert isinstance(rule, SshKeyRule)
        return rule.of_key(key, sites, name=name or comment, source="generate")

    def inspect_ssh(self, text: str, passphrase: SecretStr | None) -> OpenSshPrivateKey:
        """添加弹窗里当场认私钥：类型、指纹、备注（不保存）。"""
        return OpenSshPrivateKey.parse(text, passphrase)

    @staticmethod
    def delivery_of(kind: CredentialKind) -> DeliveryRoute:
        return RULES[kind].route
