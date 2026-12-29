from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from atlas_base import utcnow, uuid7

from ...i18n import t
from ..base.lifecycle.spec import CreateSpec

__all__ = [
    "AllocationPolicy",
    "BizRef",
    "BizType",
    "QuotaExceeded",
    "QuotaPolicy",
    "SandboxAccount",
    "SandboxBinding",
    "SandboxRef",
    "SandboxRetiring",
    "SandboxStatus",
    "Sharing",
    "Subject",
    "UserSandbox",
]


class QuotaExceeded(RuntimeError):
    pass


class SandboxRetiring(RuntimeError):
    pass


class BizType(StrEnum):
    NATIVE = "native"
    CLI_AGENT = "cli_agent"


class Subject(StrEnum):
    PERSON = "person"
    AGENT = "agent"


@dataclass(frozen=True)
class BizRef:
    biz_type: BizType
    biz_id: UUID
    user_uuid: UUID
    subject: Subject = field(default=Subject.PERSON, compare=False)


@dataclass(frozen=True)
class SandboxRef:
    sandbox_uuid: UUID


class SandboxStatus(StrEnum):
    CREATING = "creating"
    READY = "ready"
    RETIRING = "retiring"

    def serving(self) -> bool:
        return self is SandboxStatus.READY

    def counted(self) -> bool:
        return self in (SandboxStatus.CREATING, SandboxStatus.READY)


@dataclass
class SandboxBinding:
    biz: BizRef
    bound_at: datetime = field(default_factory=utcnow)
    slot: int = 0


@dataclass(frozen=True)
class Sharing:
    key: str = ""
    capacity: int | None = None


@dataclass
class UserSandbox:
    sandbox_uuid: UUID
    user_uuid: UUID
    template_code: str
    image: str
    status: SandboxStatus = SandboxStatus.CREATING
    bindings: list[SandboxBinding] = field(default_factory=list)
    created_at: datetime = field(default_factory=utcnow)
    ready_at: datetime | None = None
    share_key: str | None = None

    @property
    def ref(self) -> SandboxRef:
        return SandboxRef(self.sandbox_uuid)

    def bind(self, biz: BizRef) -> None:
        if self.status is SandboxStatus.RETIRING:
            raise SandboxRetiring(f"沙箱 {self.sandbox_uuid} 正在退役，不再接业务")
        if not any(_same_biz(b.biz, biz) for b in self.bindings):
            taken = {b.slot for b in self.bindings}
            slot = next(i for i in range(len(taken) + 1) if i not in taken)
            self.bindings.append(SandboxBinding(biz, slot=slot))

    def unbind(self, biz: BizRef) -> None:
        self.bindings = [b for b in self.bindings if not _same_biz(b.biz, biz)]

    def serves(self, biz: BizRef) -> bool:
        return any(_same_biz(b.biz, biz) for b in self.bindings)

    def binding(self, biz: BizRef) -> SandboxBinding | None:
        return next((b for b in self.bindings if _same_biz(b.biz, biz)), None)

    def vacant(self) -> bool:
        return not self.bindings

    def accepts(self, share_key: str, capacity: int | None) -> bool:
        return (
            self.share_key == share_key
            and self.status is not SandboxStatus.RETIRING
            and (capacity is None or len(self.bindings) < capacity)
        )

    def mark_ready(self, at: datetime | None = None) -> None:
        if self.status is SandboxStatus.RETIRING:
            raise SandboxRetiring(f"沙箱 {self.sandbox_uuid} 正在退役")
        self.status, self.ready_at = SandboxStatus.READY, at or utcnow()

    def mark_retiring(self) -> None:
        self.status = SandboxStatus.RETIRING


def _same_biz(a: BizRef, b: BizRef) -> bool:
    return a.biz_type == b.biz_type and a.biz_id == b.biz_id


class QuotaPolicy:
    def __init__(self, default_limit: int, agent_limit: int | None = None) -> None:
        self.default_limit = default_limit
        self.agent_limit = agent_limit

    def limit_of(self, subject: Subject) -> int:
        if subject is Subject.AGENT and self.agent_limit is not None:
            return self.agent_limit
        return self.default_limit

    def admit(self, account: SandboxAccount, subject: Subject = Subject.PERSON) -> None:
        limit = self.limit_of(subject)
        if limit <= 0:
            return
        count = sum(1 for s in account.sandboxes if s.status.counted())
        if count >= limit:
            raise QuotaExceeded(
                t(
                    "sandbox.quotaAgent",
                    count=count,
                    limit=limit,
                )
                if subject is Subject.AGENT
                else t(
                    "sandbox.quotaYou",
                    count=count,
                    limit=limit,
                )
            )


class AllocationPolicy:
    def pick(
        self, account: SandboxAccount, share_key: str | None, capacity: int | None
    ) -> UserSandbox | None:
        if share_key is None:
            return None
        open_ = [s for s in account.sandboxes if s.accepts(share_key, capacity)]
        ready = [s for s in open_ if s.status is SandboxStatus.READY]
        return next(iter(ready or open_), None)


@dataclass
class SandboxAccount:
    user_uuid: UUID
    version: int = 0
    sandboxes: list[UserSandbox] = field(default_factory=list)
    persisted: bool = False

    def get(self, sandbox_uuid: UUID) -> UserSandbox | None:
        return next((s for s in self.sandboxes if s.sandbox_uuid == sandbox_uuid), None)

    def bound(self, biz: BizRef) -> UserSandbox | None:
        return next((s for s in self.sandboxes if s.serves(biz)), None)

    def allocate(
        self,
        biz: BizRef,
        spec: CreateSpec,
        *,
        policy: AllocationPolicy,
        quota: QuotaPolicy,
        sharing: Sharing | None = None,
    ) -> UserSandbox:
        if (current := self.bound(biz)) is not None:
            return current
        key = share_key_of(biz, spec, sharing)
        chosen = policy.pick(self, key, sharing.capacity if sharing is not None else None)
        if chosen is None:
            quota.admit(self, biz.subject)
            chosen = UserSandbox(
                sandbox_uuid=uuid7(),
                user_uuid=self.user_uuid,
                template_code=spec.template,
                image=spec.image,
                share_key=key,
            )
            self.sandboxes.append(chosen)
        chosen.bind(biz)
        return chosen

    def unbind(self, biz: BizRef) -> UserSandbox | None:
        current = self.bound(biz)
        if current is None:
            return None
        current.bindings = [b for b in current.bindings if not _same_biz(b.biz, biz)]
        return current if current.vacant() else None

    def retire(self, sandbox_uuid: UUID) -> UserSandbox:
        sb = self.get(sandbox_uuid)
        if sb is None:
            raise LookupError(f"沙箱 {sandbox_uuid} 不在 {self.user_uuid} 名下")
        sb.mark_retiring()
        return sb

    def remove(self, sandbox_uuid: UUID) -> None:
        self.sandboxes = [s for s in self.sandboxes if s.sandbox_uuid != sandbox_uuid]


def share_key_of(biz: BizRef, spec: CreateSpec, sharing: Sharing | None) -> str | None:
    if sharing is None:
        return None
    return "|".join((biz.biz_type.value, spec.template, spec.image, sharing.key))
