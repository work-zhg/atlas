from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Person, SystemCaller
from ..db.session import get_session
from ..wiring import Message

__all__ = ["ManagerDep", "MessageDep", "PersonDep", "SessionDep", "SystemDep"]

SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def _message(request: Request) -> Message:
    return request.app.state.message


MessageDep = Annotated[Message, Depends(_message)]


async def _system(request: Request, ms: MessageDep) -> SystemCaller:
    return ms.access.system(request.headers)


async def _person(request: Request, ms: MessageDep) -> Person:
    return await ms.access.person(request.headers)


async def _manager(request: Request, ms: MessageDep) -> Person:
    return await ms.access.manager(request.headers)


SystemDep = Annotated[SystemCaller, Depends(_system)]
PersonDep = Annotated[Person, Depends(_person)]
ManagerDep = Annotated[Person, Depends(_manager)]
