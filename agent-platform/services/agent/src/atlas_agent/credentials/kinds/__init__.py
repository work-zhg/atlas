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
    def __init__(self, generator: KeyPairGenerator | None = None) -> None:
        self._generator = generator or KeyPairGenerator()

    def validate(
        self, kind: CredentialKind, draft: Draft, current: Current | None = None
    ) -> Validated:
        return RULES[kind].validate(draft, current)

    def generate_ssh(
        self, sites: tuple[Site, ...], comment: str, *, name: str | None = None
    ) -> Validated:
        key = self._generator.generate(comment)
        rule = RULES[CredentialKind.SSH]
        assert isinstance(rule, SshKeyRule)
        return rule.of_key(key, sites, name=name or comment, source="generate")

    def inspect_ssh(self, text: str, passphrase: SecretStr | None) -> OpenSshPrivateKey:
        return OpenSshPrivateKey.parse(text, passphrase)

    @staticmethod
    def delivery_of(kind: CredentialKind) -> DeliveryRoute:
        return RULES[kind].route
