from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from atlas_base import Text, joined
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import GwMarketModel, GwParamStyle, GwRoute
from .errors import Conflict, Invalid, NotFound
from .i18n import t
from .notify import ConfigNotifier
from .shared.params import ParamStyle, style_problems

__all__ = [
    "STYLE_CODE_PATTERN",
    "StyleInput",
    "StyleService",
    "shown_description",
    "shown_name",
]

logger = logging.getLogger(__name__)

STYLE_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


_BUILTIN: dict[str, tuple[Text, Text]] = {
    "standard": (
        t("style.standard"),
        t("style.standardAbout"),
    ),
    "qwen": (
        t("style.qwen"),
        t("style.qwenAbout"),
    ),
}


def shown_name(row: GwParamStyle) -> str:
    return _known(row.code, 0, row.name)


def shown_description(row: GwParamStyle) -> str:
    return _known(row.code, 1, row.description)


def _known(code: str, at: int, stored: str) -> str:
    known = _BUILTIN.get(code)
    return known[at] if known and known[at] == stored else stored


@dataclass(frozen=True)
class StyleInput:
    name: str
    description: str = ""
    base: str | None = None
    templates: dict[str, Any] | None = None


class StyleService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def rows(self) -> list[GwParamStyle]:
        return list(
            await self.session.scalars(
                select(GwParamStyle).order_by(GwParamStyle.builtin.desc(), GwParamStyle.code)
            )
        )

    async def codes(self) -> set[str]:
        return set(await self.session.scalars(select(GwParamStyle.code)))

    async def get(self, code: str) -> GwParamStyle:
        row = await self.session.scalar(select(GwParamStyle).where(GwParamStyle.code == code))
        if row is None:
            raise NotFound(t("style.notFound", style=code))
        return row

    async def check_exists(self, code: str) -> None:
        if code not in await self.codes():
            raise Invalid(t("style.notFound", style=code))

    async def create(self, code: str, data: StyleInput, *, actor: str) -> GwParamStyle:
        code = code.strip()
        if not STYLE_CODE_PATTERN.match(code):
            raise Invalid(t("style.badCode"))
        if code in await self.codes():
            raise Conflict(t("style.codeTaken", style=code))
        row = GwParamStyle(code=code, created_by=actor, updated_by=actor)
        await self._apply(row, data)
        self.session.add(row)
        await self.session.flush()
        _changed(self.session, actor, "param_style.create", code)
        return row

    async def update(self, code: str, data: StyleInput, *, actor: str) -> GwParamStyle:
        row = await self.get(code)
        await self._apply(row, data)
        row.updated_by = actor
        _changed(self.session, actor, "param_style.update", code)
        return row

    async def delete(self, code: str, *, actor: str) -> None:
        row = await self.get(code)
        if row.builtin:
            raise Conflict(t("style.builtin"))
        with TenantScope.system(SystemReason.OPS):
            routes = await self.session.scalar(
                select(func.count()).select_from(GwRoute).where(GwRoute.param_style == code)
            )
        markets = await self.session.scalar(
            select(func.count()).select_from(GwMarketModel).where(GwMarketModel.param_style == code)
        )
        if routes or markets:
            raise Conflict(
                t(
                    "style.inUse",
                    routes=routes or 0,
                    markets=markets or 0,
                )
            )
        bases = await self.session.scalar(
            select(func.count()).select_from(GwParamStyle).where(GwParamStyle.base == code)
        )
        if bases:
            raise Conflict(t("style.inherited"))
        await self.session.delete(row)
        _changed(self.session, actor, "param_style.delete", code)

    async def _apply(self, row: GwParamStyle, data: StyleInput) -> None:
        name = data.name.strip()
        if not name:
            raise Invalid(t("style.nameRequired"))
        base = (data.base or "").strip() or None
        templates = data.templates or {}
        style = ParamStyle(row.code, name, data.description, base, templates)
        problems = style_problems(style, await self.codes())
        if problems:
            raise Invalid(joined(problems))
        row.name = name[:100]
        row.description = data.description
        row.base = base
        row.templates = templates


def _changed(session: AsyncSession, actor: str, action: str, code: str) -> None:
    logger.info("参数映射：%s %s（%s）", action, code, actor)
    ConfigNotifier.mark(session, tenant_changed=True)
