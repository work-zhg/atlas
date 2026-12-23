"""参数写法（shared/params.py 的 ParamStyle）：平台级，平台运营在运营中心维护，企业加线路时选。

    列出 / 查看      企业的模型管理员加线路时要选（只读）；运营中心要编辑
    新建 / 修改      模板按 style_problems 校验；改完全平台的网关重新加载（全局配置版本号）
    删除            内置的不能删；还有线路、市场模型用着的不能删

★ 来了一家新厂商、某个通用参数换了写法：运营新建一个写法（可以在已有写法的基础上只改不一样的），
  企业在线路上选它，不用发版。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import GwMarketModel, GwParamStyle, GwRoute
from .errors import Conflict, Invalid, NotFound
from .notify import ConfigNotifier
from .shared.params import ParamStyle, style_problems

__all__ = ["STYLE_CODE_PATTERN", "StyleInput", "StyleService"]

logger = logging.getLogger(__name__)

STYLE_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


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
            raise NotFound(f"没有叫 {code} 的参数写法")
        return row

    async def check_exists(self, code: str) -> None:
        if code not in await self.codes():
            raise Invalid(f"没有叫 {code} 的参数写法")

    async def create(self, code: str, data: StyleInput, *, actor: str) -> GwParamStyle:
        code = code.strip()
        if not STYLE_CODE_PATTERN.match(code):
            raise Invalid("写法编码只能用小写字母、数字、- 和 _，以字母开头，最长 64 个字符")
        if code in await self.codes():
            raise Conflict(f"已经有叫 {code} 的参数写法了")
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
            raise Conflict("产品自带的写法不能删，可以改")
        with TenantScope.system(SystemReason.OPS):
            routes = await self.session.scalar(
                select(func.count()).select_from(GwRoute).where(GwRoute.param_style == code)
            )
        markets = await self.session.scalar(
            select(func.count()).select_from(GwMarketModel).where(GwMarketModel.param_style == code)
        )
        if routes or markets:
            raise Conflict(
                f"还有 {routes or 0} 条线路、{markets or 0} 个市场模型用着这个写法，先改掉"
            )
        bases = await self.session.scalar(
            select(func.count()).select_from(GwParamStyle).where(GwParamStyle.base == code)
        )
        if bases:
            raise Conflict("还有别的写法以它为基础，先改掉")
        await self.session.delete(row)
        _changed(self.session, actor, "param_style.delete", code)

    async def _apply(self, row: GwParamStyle, data: StyleInput) -> None:
        name = data.name.strip()
        if not name:
            raise Invalid("写法要有名字")
        base = (data.base or "").strip() or None
        templates = data.templates or {}
        style = ParamStyle(row.code, name, data.description, base, templates)
        problems = style_problems(style, await self.codes())
        if problems:
            raise Invalid("；".join(problems))
        row.name = name[:100]
        row.description = data.description
        row.base = base
        row.templates = templates


def _changed(session: AsyncSession, actor: str, action: str, code: str) -> None:
    """写法是平台级的：不进各租户的操作日志（运营中心那边有运营审计），只记日志；全平台重新加载。"""
    logger.info("参数写法：%s %s（%s）", action, code, actor)
    ConfigNotifier.mark(session, tenant_changed=True)
