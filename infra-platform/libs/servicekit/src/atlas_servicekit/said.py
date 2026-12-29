from __future__ import annotations

from typing import Annotated, Any

from atlas_base import localize_all
from pydantic import BeforeValidator

__all__ = ["Said", "SaidJSON"]

Said = Annotated[str, BeforeValidator(localize_all)]
SaidJSON = Annotated[dict[str, Any], BeforeValidator(localize_all)]
