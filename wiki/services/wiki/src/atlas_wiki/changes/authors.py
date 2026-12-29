from __future__ import annotations

from dataclasses import dataclass

from ..access import Caller, UserCenterGateway
from ..repo import Author

__all__ = ["Authors", "Signature"]


@dataclass(frozen=True)
class Signature:
    author: Author
    edited_by: str | None


class Authors:
    def __init__(self, uc: UserCenterGateway, mail_domain: str) -> None:
        self._uc = uc
        self._mail_domain = mail_domain

    def own(self, caller: Caller) -> Author:
        return self._author(caller.auth_uid, caller.name)

    async def on_behalf(self, caller: Caller) -> Signature:
        if caller.uid == caller.auth_uid:
            return Signature(self.own(caller), None)
        asked = (await self._uc.users([caller.uid])).get(caller.uid)
        name = (asked["name"] or asked["account"]) if asked is not None else caller.uid
        return Signature(self._author(caller.uid, name), caller.name)

    def _author(self, uid: str, name: str) -> Author:
        return Author(name, f"{uid}@{self._mail_domain}")
