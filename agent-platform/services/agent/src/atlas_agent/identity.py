from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends

from .auth.dependency import current_principal
from .auth.principal import Principal


async def current_user(principal: Annotated[Principal, Depends(current_principal)]) -> UUID:
    return principal.uid
