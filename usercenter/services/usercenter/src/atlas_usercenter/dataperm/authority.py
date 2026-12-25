from __future__ import annotations

from dataclasses import dataclass

from ..db.models import App, User

__all__ = ["GrantAuthority"]


@dataclass(frozen=True)
class GrantAuthority:
    person: User | None
    app: App | None = None
    can_grant_types: bool = False

    @classmethod
    def of_person(cls, user: User, *, can_grant_types: bool = False) -> GrantAuthority:
        return cls(user, can_grant_types=can_grant_types)

    @classmethod
    def of_app(cls, app: App, operator: User | None = None) -> GrantAuthority:
        return cls(operator, app)
