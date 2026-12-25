from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal

__all__ = ["EgressRule", "MitmTrust", "NetworkPolicy", "policy_json"]

Action = Literal["allow", "deny"]


@dataclass(frozen=True)
class EgressRule:
    action: Action
    target: str

    def __post_init__(self) -> None:
        if self.action not in ("allow", "deny"):
            raise ValueError(f"出站规则的动作只能是 allow 或 deny：{self.action!r}")
        if not self.target or self.target != self.target.strip():
            raise ValueError(f"出站规则的目标不能为空或带空白：{self.target!r}")


@dataclass(frozen=True)
class MitmTrust:
    bundle: str = "/opt/opensandbox/merged-ca-certificates.pem"
    inherited: tuple[str, ...] = ("NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE")

    def env(self) -> dict[str, str]:
        return {"GIT_SSL_CAINFO": self.bundle, "CURL_CA_BUNDLE": self.bundle}


@dataclass(frozen=True)
class NetworkPolicy:
    default: Action
    rules: tuple[EgressRule, ...] = ()
    inject_credentials: bool = False

    def __post_init__(self) -> None:
        if self.default not in ("allow", "deny"):
            raise ValueError(f"出站策略的默认动作只能是 allow 或 deny：{self.default!r}")

    @classmethod
    def deny_all(cls) -> NetworkPolicy:
        return cls(default="deny")

    @classmethod
    def allow_all(cls) -> NetworkPolicy:
        return cls(default="allow")

    def allowing(self, *targets: str) -> NetworkPolicy:
        return replace(self, rules=self.rules + tuple(EgressRule("allow", t) for t in targets))

    def denying(self, *targets: str) -> NetworkPolicy:
        return replace(self, rules=self.rules + tuple(EgressRule("deny", t) for t in targets))

    def with_credentials(self) -> NetworkPolicy:
        return replace(self, inject_credentials=True)

    def trust(self) -> MitmTrust | None:
        return MitmTrust() if self.inject_credentials else None


def policy_json(policy: NetworkPolicy) -> dict[str, Any]:
    body: dict[str, Any] = {"networkPolicy": {"defaultAction": policy.default}}
    if policy.rules:
        body["networkPolicy"]["egress"] = [
            {"action": r.action, "target": r.target} for r in policy.rules
        ]
    if policy.inject_credentials:
        body["credentialProxy"] = {"enabled": True}
    return body
