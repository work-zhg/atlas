from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_dataviews import ViewRights, ViewsUnreadable
from atlas_ucclient import Level

from ..access import AccessControl, Caller, whom_to_ask
from ..errors import Forbidden, Unavailable
from ..i18n import t
from ..sources import Origin
from .model import Dataset

__all__ = ["EditRule", "Locked"]


@dataclass(frozen=True)
class Locked:
    code: str
    message: str

    def refused(self) -> Forbidden:
        return Forbidden(self.code, self.message)


class EditRule:
    def __init__(self, access: AccessControl, rights: ViewRights) -> None:
        self._access = access
        self._rights = rights

    async def check(self, caller: Caller, ds: Dataset) -> None:
        if (locked := (await self.locked(caller, [ds])).get(ds.dataset_uuid)) is not None:
            raise locked.refused()

    async def removable(self, caller: Caller, ds: Dataset) -> None:
        if (locked := _role(caller, ds)) is not None:
            raise locked.refused()
        await self._access.can_read(caller, ds.ref())

    async def locked(self, caller: Caller, datasets: Sequence[Dataset]) -> dict[UUID, Locked]:
        out = {d.dataset_uuid: x for d in datasets if (x := _role(caller, d)) is not None}
        hidden = [d for d in datasets if d.dataset_uuid not in out and not caller.readable(d.ref())]
        ask = await self._access.owners(caller, [d.dataset_uuid for d in hidden])
        for d in hidden:
            said = whom_to_ask(ask.get(d.dataset_uuid, []))
            out[d.dataset_uuid] = Locked("NO_DATA_PERMISSION", said)
        if not caller.platform:
            for d in datasets:
                if d.origin == Origin.METRICS.value:
                    out.setdefault(d.dataset_uuid, _platform_only())
        left = [d for d in datasets if d.dataset_uuid not in out and d.views]
        return out | await self._views(caller, left)

    async def _views(self, caller: Caller, datasets: Sequence[Dataset]) -> dict[UUID, Locked]:
        names = {n for d in datasets for n in d.views}
        if not names:
            return {}
        levels = await self._rights.levels(caller.asker, names)
        denied = {n for n in names if levels.get(n, Level.NONE) < Level.READ}
        if not denied:
            return {}
        known, owners = await self._known(caller, denied & {*levels})
        out: dict[UUID, Locked] = {}
        for d in datasets:
            if (first := next((n for n in d.views if n in denied), None)) is None:
                continue
            if first not in levels:
                out[d.dataset_uuid] = _platform_only()
                continue
            title, people = known.get(first, first), owners.get(first, [])
            said = (
                t("dataset.viewDenied", view=title, people=people)
                if people
                else t("dataset.viewDeniedAdmin", view=title)
            )
            out[d.dataset_uuid] = Locked("VIEW_DENIED", said)
        return out

    async def _known(
        self, caller: Caller, names: set[str]
    ) -> tuple[Mapping[str, str], dict[str, list[str]]]:
        try:
            return await self._rights.titles(), await self._rights.owners_of(caller.asker, names)
        except (ViewsUnreadable, Unavailable):
            return {}, {}


def _platform_only() -> Locked:
    return Locked("PLATFORM_ONLY", t("access.platformOnly"))


def _role(caller: Caller, ds: Dataset) -> Locked | None:
    if not caller.manager:
        return Locked("MANAGER_ONLY", t("access.managerOnly"))
    if ds.preset is not None:
        return Locked("PRESET_READONLY", t("dataset.preset"))
    return None
