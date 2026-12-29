from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence

from ..errors import Forbidden, NotFound
from ..i18n import t

__all__ = ["ClientTypePolicy"]


class ClientTypePolicy:
    def __init__(self, client_types: Mapping[str, Sequence[str]]) -> None:
        self._types = client_types

    def known(self, client_type: str) -> bool:
        return client_type in self._types

    def items(self) -> Iterator[tuple[str, Sequence[str]]]:
        return iter(self._types.items())

    def require(self, client_type: str, app: str) -> None:
        apps = self._types.get(client_type)
        if apps is None:
            raise NotFound(
                t("client.typeUnknown", client_type=client_type), code="CLIENT_TYPE_UNKNOWN"
            )
        if app not in apps:
            raise Forbidden(
                t("client.appForbidden", app=app or t("app.unknown"), client_type=client_type),
                code="CLIENT_TYPE_FORBIDDEN",
            )
