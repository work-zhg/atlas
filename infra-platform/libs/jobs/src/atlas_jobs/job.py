from __future__ import annotations

import builtins
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict


class NoParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Job:
    type: ClassVar[str]
    description: ClassVar[str] = ""
    Params: ClassVar[builtins.type[BaseModel]] = NoParams

    def execute(self, ctx: JobContext, params: Any) -> Awaitable[None] | None:
        raise NotImplementedError


@dataclass(frozen=True)
class JobContext:
    job_name: str
    fired_at: datetime

    def still_held(self) -> bool:
        return True
