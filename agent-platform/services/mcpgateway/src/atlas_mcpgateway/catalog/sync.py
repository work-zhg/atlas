from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from uuid import UUID

from atlas_base import said, utcnow

from ..db.models import AnyService, AnyTool, McpTool
from ..errors import Invalid, TooSoon
from ..i18n import t
from ..params import DISCOVERY_TIMEOUT_S, MANUAL_REFRESH_MIN_S, REFRESH_INTERVAL_S, gateway_config
from ..upstream import DiscoveryFailed
from ..upstream.gateway import UpstreamGateway
from ..upstream.kinds import ServiceKind
from .definitions import ToolDefinition, content_hash, normalize
from .repository import ServiceRepository

logger = logging.getLogger(__name__)

__all__ = ["DefinitionSync", "tool_from"]


def tool_from(d: ToolDefinition, model: Any = McpTool) -> AnyTool:
    return model(
        name=d.name,
        description=d.description,
        input_schema=d.input_schema,
        annotations=d.annotations,
        effect=d.effect,
        digest=d.digest,
        issues=list(d.issues),
        status="active",
    )


class DefinitionSync:
    def __init__(self, repo: ServiceRepository, upstream: UpstreamGateway) -> None:
        self._repo = repo
        self._upstream = upstream

    async def claim_due(self) -> list[tuple[str, UUID]]:
        interval, timeout = await gateway_config().get_many(REFRESH_INTERVAL_S, DISCOVERY_TIMEOUT_S)
        now = utcnow()
        return await self._repo.claim_due(
            due=now - timedelta(seconds=interval),
            lease=now - timedelta(seconds=max(timeout * 4, 60)),
            now=now,
        )

    async def refresh(self, row: AnyService, *, manual: bool = False) -> list[str]:
        if row.kind != ServiceKind.MCP:
            raise Invalid(t("refresh.proxyOnly"))
        config = gateway_config()
        if manual and row.fetched_at is not None:
            since = (utcnow() - row.fetched_at).total_seconds()
            least = await config.get(MANUAL_REFRESH_MIN_S)
            if since < least:
                raise TooSoon(t("refresh.tooSoon", count=least), service=row.name)
        timeout = await config.get(DISCOVERY_TIMEOUT_S)
        try:
            found = await self._upstream.discover(row.upstream_spec(), timeout_s=timeout)
            error = None
        except DiscoveryFailed as exc:
            found, error = None, said(exc)
        await self._repo.lock(row)
        row.fetched_at = utcnow()
        row.refresh_claimed_at = None
        if found is None:
            logger.warning("MCP 服务 %s 刷新失败，继续使用旧定义：%s", row.name, error)
            row.fetch_problem = error
            return []
        row.fetch_problem = None
        return await self.apply(row, [normalize(row.name, t) for t in found.tools])

    async def apply(self, svc: AnyService, defs: Sequence[ToolDefinition]) -> list[str]:
        session = self._repo.session
        rows = {t.name: t for t in await self._repo.tools(svc, include_removed=True)}
        now = utcnow()
        changed: list[str] = []
        removed: list[str] = []
        seen: set[str] = set()
        for d in defs:
            if d.name in seen:
                continue
            seen.add(d.name)
            row = rows.get(d.name)
            if row is None:
                row = tool_from(d)
                row.service_uuid = svc.uuid
                rows[d.name] = row
                session.add(row)
                changed.append(d.name)
                continue
            if row.digest != d.digest:
                row.previous = {
                    "description": row.description,
                    "input_schema": row.input_schema,
                    "annotations": row.annotations,
                    "digest": row.digest,
                }
                row.changed_at = now
                changed.append(d.name)
            elif row.removed_at is not None:
                changed.append(d.name)
            row.description, row.input_schema = d.description, d.input_schema
            row.annotations, row.digest, row.effect = d.annotations, d.digest, d.effect
            row.issues = list(d.issues)
            row.removed_at = None
        for name, row in rows.items():
            if name not in seen and row.removed_at is None:
                row.removed_at = now
                changed.append(name)
                removed.append(name)
        digest = content_hash(r.digest for r in rows.values() if r.removed_at is None)
        if digest != svc.content_hash:
            if svc.content_hash is not None:
                logger.info("MCP 服务 %s 的工具定义变了：%s", svc.name, "、".join(changed))
            svc.content_hash = digest
            svc.changed_at = now
        await session.flush()
        return removed
