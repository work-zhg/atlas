from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from uuid import UUID

from atlas_ucclient import BatchCache, Level, UserCenterClient, identity_headers

from .contract import DATA_TYPE
from .model import Asker, DataView

__all__ = ["KEEP_S", "ViewGrants"]

KEEP_S = 30.0
OWNERS_SHOWN = 3


class ViewGrants:
    def __init__(
        self, client: UserCenterClient, *, app: str, keep_s: Callable[[], float] = lambda: KEEP_S
    ) -> None:
        self._client = client
        self._app = app
        self._keep_s = keep_s
        self._levels: BatchCache[tuple[UUID, str, str], Level] = BatchCache()

    async def levels(self, asker: Asker, names: Collection[str]) -> dict[str, Level]:
        uid = asker.uid
        if uid is None or not names:
            return dict.fromkeys(names, Level.NONE)
        tenant = asker.tenant_uuid

        async def load(
            keys: Sequence[tuple[UUID, str, str]],
        ) -> Mapping[tuple[UUID, str, str], Level]:
            found = await self._acting(asker).levels(DATA_TYPE, [k[2] for k in keys], uid)
            return {k: Level.of(found.get(k[2])) for k in keys}

        held = await self._levels.get_many([(tenant, uid, n) for n in names], self._keep_s(), load)
        return {name: level for (_, _, name), level in held.items()}

    async def owners(self, asker: Asker, views: Collection[DataView]) -> dict[str, list[str]]:
        if not views:
            return {}
        acl = await self._acting(asker).acl(DATA_TYPE, [v.name for v in views])
        return {
            name: [g["subject"]["name"] for g in grants if g["permission"] == "OWNER"][
                :OWNERS_SHOWN
            ]
            for name, grants in acl.items()
        }

    def _acting(self, asker: Asker) -> UserCenterClient:
        return self._client.acting(identity_headers(self._app, asker.tenant_uuid, asker.uid))
