"""删企业时每个领域清掉自己的数据：各写一份 purge_tenant，这里定次序。

★ 次序由外键定：先删引用别人的（授权、岗位），再删人和部门，最后是没有外键的日志、审计。
  加了带 tenant_uuid 的新表，要加进它所属领域的 purge.py（测试会查有没有漏）。
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.purge import purge_tenant as _auth
from ..authz.purge import purge_tenant as _authz
from ..catalog.purge import purge_tenant as _catalog
from ..dataperm.purge import purge_tenant as _dataperm
from ..directory.purge import purge_tenant as _directory
from ..kernel.purge import purge_tenant as _audit

__all__ = ["PURGES", "TenantPurge"]


class TenantPurge(Protocol):
    async def __call__(self, session: AsyncSession, tenant_uuid: UUID) -> dict[str, int]:
        """清掉这个企业的数据 → {表名: 行数}。在跨租户范围里调。"""


PURGES: tuple[TenantPurge, ...] = (_dataperm, _authz, _catalog, _directory, _auth, _audit)
