from __future__ import annotations

import builtins
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_notices import Notices
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ServiceModel
from ..errors import InvalidReference
from ..i18n import t
from ..notices import SERVICE_MODEL_CHANGED
from ..providers.llm.model_platform import ClientKey, ModelPlatformClient, ModelPlatformUnavailable
from ..repositories.service_model import (
    ServiceModelRepository,
    follow_changes,
    reset_service_model_cache,
)

if TYPE_CHECKING:
    from ..settings import Settings

logger = logging.getLogger(__name__)

__all__ = [
    "PURPOSES",
    "SERVICE_CLIENT_TYPE",
    "Purpose",
    "ServiceModelService",
    "binding_problem",
    "follow_changes",
    "reset_service_model_cache",
]


@dataclass(frozen=True)
class Purpose:
    name: str
    client_code: str
    without: str


PURPOSES: dict[str, Purpose] = {
    "title": Purpose(t("purpose.title"), "session-title", t("purpose.titleWithout")),
    "memory_backfill": Purpose(t("purpose.memory"), "memory-backfill", t("purpose.memoryWithout")),
    "approval_judge": Purpose(t("purpose.judge"), "approval-judge", t("purpose.judgeWithout")),
    "completion_check": Purpose(
        t("purpose.completion"), "completion-check", t("purpose.completionWithout")
    ),
    "capability_select": Purpose(
        t("purpose.select"), "capability-select", t("purpose.selectWithout")
    ),
}
SERVICE_CLIENT_TYPE = "Service"


def binding_problem(key: ClientKey | None, binding: ServiceModel) -> str | None:
    if key is None:
        return t("purpose.noKey", client_type=binding.client_type, client_code=binding.client_code)
    if (why := key.problem()) is not None:
        return why
    chosen = key.get(binding.model)
    if chosen is None:
        return t(
            "purpose.modelNotInKey",
            client_type=binding.client_type,
            client_code=binding.client_code,
            model=binding.model,
        )
    if not chosen.usable:
        return t("model.protocolUnsupported", model=chosen.display_name)
    return None


@dataclass(frozen=True)
class ServiceModelView:
    purpose: str
    name: str
    without: str
    default_client_type: str
    default_client_code: str
    client_type: str | None
    client_code: str | None
    model: str | None
    ready: bool
    problem: str | None


def _view(
    purpose: str,
    row: ServiceModel | None,
    keys: Mapping[tuple[str, str], ClientKey | ModelPlatformUnavailable | None],
) -> ServiceModelView:
    p = PURPOSES[purpose]
    fixed = (purpose, p.name, p.without, SERVICE_CLIENT_TYPE, p.client_code)
    if row is None:
        return ServiceModelView(*fixed, None, None, None, False, t("purpose.notSet"))
    key = keys[row.client_type, row.client_code]
    problem = (
        t("model.platformDown", reason=key)
        if isinstance(key, ModelPlatformUnavailable)
        else binding_problem(key, row)
    )
    return ServiceModelView(
        *fixed, row.client_type, row.client_code, row.model, problem is None, problem
    )


class ServiceModelService:
    def __init__(self, session: AsyncSession, settings: Settings, notices: Notices) -> None:
        self._s = session
        self._repo = ServiceModelRepository(session)
        self._settings = settings
        self._notices = notices

    async def list(self) -> list[ServiceModelView]:
        rows = await self._repo.list()
        keys: dict[tuple[str, str], ClientKey | ModelPlatformUnavailable | None] = {}
        # 逐个：不同的 Key 才各取一次，用途一共四个
        for slot in {(r.client_type, r.client_code) for r in rows.values()}:
            try:
                keys[slot] = await ModelPlatformClient(self._settings).current_key(*slot)
            except ModelPlatformUnavailable as exc:
                keys[slot] = exc
        return [_view(purpose, rows.get(purpose), keys) for purpose in PURPOSES]

    async def set(
        self,
        purpose: str,
        *,
        client_type: str,
        client_code: str,
        model: str,
        actor: UUID | None,
    ) -> ServiceModelView:
        [view] = await self.set_many(
            [purpose], client_type=client_type, client_code=client_code, model=model, actor=actor
        )
        return view

    async def set_many(
        self,
        purposes: Sequence[str],
        *,
        client_type: str,
        client_code: str,
        model: str,
        actor: UUID | None,
    ) -> builtins.list[ServiceModelView]:
        for purpose in purposes:
            if purpose not in PURPOSES:
                raise InvalidReference(t("purpose.unknown", purpose=purpose), purpose=purpose)
        key = await ModelPlatformClient(self._settings).current_key(client_type, client_code)
        rows = {
            purpose: ServiceModel(
                purpose=purpose,
                client_type=client_type,
                client_code=client_code,
                model=model,
                updated_by_uuid=actor,
            )
            for purpose in purposes
        }
        if rows and (problem := binding_problem(key, next(iter(rows.values())))) is not None:
            raise InvalidReference(t("purpose.notReady", problem=problem))
        await self._repo.save(rows.values())
        for purpose in rows:
            self._notices.after_commit(self._s, SERVICE_MODEL_CHANGED, purpose)
        return [_view(p, row, {(client_type, client_code): key}) for p, row in rows.items()]

    async def clear(self, purpose: str) -> None:
        if await self._repo.delete(purpose):
            self._notices.after_commit(self._s, SERVICE_MODEL_CHANGED, purpose)
