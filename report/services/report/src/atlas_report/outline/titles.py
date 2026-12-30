from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from uuid import UUID

from atlas_base import listed

from ..errors import Invalid
from ..i18n import t
from .names import picked, same_name

__all__ = ["Titled", "told_apart"]


def told_apart(titles: Iterable[str]) -> list[str]:
    given = [title or t("outline.untitled", n=i) for i, title in enumerate(titles, 1)]
    total, seen, out = Counter(map(str, given)), Counter[str](), []
    for title in given:
        seen[str(title)] += 1
        again = total[str(title)] > 1
        out.append(t("outline.nthTitle", title=title, n=seen[str(title)]) if again else title)
    return out


class Titled:
    def __init__(self, ones: Sequence[tuple[UUID, str]]) -> None:
        self.names = told_apart(title for _, title in ones)
        self._ones = [(uuid, (name,)) for (uuid, _), name in zip(ones, self.names, strict=True)]

    def find(self, said: str) -> UUID | None:
        return next(iter(picked(said, self._ones)), None)

    def chart(self, said: str) -> UUID:
        return self._must(said, "chart")

    def filter(self, said: str) -> UUID:
        return self._must(said, "filter")

    def _must(self, said: str, what: str) -> UUID:
        found = self.find(said)
        if found is None:
            choices = listed(self.names)
            raise Invalid(
                "OUTLINE_UNKNOWN",
                t("outline.noChart", chart=said, choices=choices)
                if what == "chart"
                else t("outline.noFilter", filter=said, choices=choices),
            )
        return found

    def distinct(self, given: Iterable[str]) -> None:
        for title in given:
            if sum(same_name(title, name) for name in self.names) != 1:
                raise Invalid("OUTLINE_UNCLEAR", t("outline.titleTaken", title=title))
