from __future__ import annotations

from collections.abc import Iterable, Sequence
from uuid import UUID

from atlas_base import listed

from ..errors import Invalid
from ..i18n import t
from ..notify.channels import ChannelView
from ..notify.model import channel_title

__all__ = ["ChannelNames"]


def _fold(said: str) -> str:
    return "".join(said.split()).casefold()


class ChannelNames:
    def __init__(self, channels: Sequence[ChannelView]) -> None:
        self.channels = {c.row.channel_uuid: c for c in channels}

    @property
    def usable(self) -> dict[UUID, bool]:
        return {uuid: c.usable for uuid, c in self.channels.items()}

    def uuids(self, said: Iterable[str]) -> list[UUID]:
        known = {_fold(c.row.name): uuid for uuid, c in self.channels.items()}
        known |= {_fold(self.name(uuid)): uuid for uuid in self.channels}
        wanted = [*dict.fromkeys(said)]
        missing = [name for name in wanted if _fold(name) not in known]
        if missing and not self.channels:
            raise Invalid("OUTLINE_UNKNOWN", t("outline.noChannels"))
        if missing:
            raise Invalid(
                "OUTLINE_UNKNOWN",
                t(
                    "outline.noChannel",
                    names=listed(missing),
                    choices=listed(self.name(uuid) for uuid in self.channels),
                ),
            )
        return [known[_fold(name)] for name in wanted]

    def name(self, uuid: UUID) -> str:
        return channel_title(self.channels[uuid].row.name)

    def names(self, uuids: Iterable[UUID]) -> list[str]:
        return [self.name(u) for u in dict.fromkeys(uuids) if u in self.channels]
