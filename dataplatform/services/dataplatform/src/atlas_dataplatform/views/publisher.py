from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass

from atlas_dataviews import CATALOG_VIEW, FRESHNESS_VIEW, ViewKind

from ..catalog import CatalogService, TransformFile
from ..warehouse import (
    FRESHNESS_TABLE,
    ColumnSpec,
    ViewSpec,
    Warehouse,
    WarehouseError,
    WarehouseErrorKind,
    Zone,
)
from ..warehouse.model import identifier
from .definition import definitions

__all__ = ["ViewPublisher", "render"]

logger = logging.getLogger(__name__)

_CATALOG_COLUMNS = (
    ColumnSpec("view_name", "", "视图"),
    ColumnSpec("definition", "", "名称、字段和更新频率"),
    ColumnSpec("version", "", "发布的版本"),
)
_FRESHNESS_COLUMNS = (
    ColumnSpec("table_name", "", "视图"),
    ColumnSpec("data_until", "", "数据截至"),
    ColumnSpec("released_at", "", "发布时间（UTC）"),
    ColumnSpec("reconciled", "", "是否对过账"),
)


def _body(file: TransformFile) -> ViewSpec:
    columns = tuple(c.spec() for c in file.columns)
    listed = ", ".join(f"`{identifier(c.name)}`" for c in columns)
    source = f"`{file.layer.zone.value}`.`{identifier(file.code)}`"
    return ViewSpec(file.code, file.title, columns, f"SELECT {listed} FROM {source}")


def _freshness(names: Sequence[str]) -> ViewSpec:
    listed = ", ".join(f"'{identifier(n)}'" for n in names)
    return ViewSpec(
        FRESHNESS_VIEW,
        "数据更新情况",
        _FRESHNESS_COLUMNS,
        "SELECT `table_name`, "
        "COALESCE(`data_until`, CAST(DATE_ADD(`biz_date`, INTERVAL 1 DAY) AS DATETIME)), "
        "`released_at`, COALESCE(`settled`, TRUE) "
        f"FROM `{Zone.MODELED.value}`.`{FRESHNESS_TABLE}` "
        f"WHERE `table_name` IN ({listed})",
    )


def _catalog(rows: Sequence[tuple[str, str, str]]) -> ViewSpec:
    lines = ["SELECT " + ", ".join(f"'{cell}'" for cell in row) for row in rows]
    return ViewSpec(CATALOG_VIEW, "视图目录", _CATALOG_COLUMNS, " UNION ALL ".join(lines))


@dataclass(frozen=True)
class Edition:
    rows: tuple[tuple[str, str, str], ...]
    specs: tuple[ViewSpec, ...]


def render(files: Sequence[TransformFile]) -> Edition:
    mine = sorted(files, key=lambda f: f.code)
    views = definitions(mine)
    specs = [*map(_body, mine), _freshness([f.code for f in mine])]
    sample = [[s.name, s.comment, s.select] for s in specs] + [[v.name, v.dump()] for v in views]
    version = hashlib.sha256(json.dumps(sample, ensure_ascii=False).encode()).hexdigest()[:16]
    rows = tuple((v.name, v.dump(), version) for v in views)
    return Edition(rows, (*specs, _catalog(rows)))


class ViewPublisher:
    def __init__(self, catalog: CatalogService, warehouse: Warehouse) -> None:
        self._catalog = catalog
        self._warehouse = warehouse

    async def publish(self) -> list[str]:
        done: list[str] = []
        # 逐个：企业视图库、平台视图库，只有两个
        for kind in ViewKind:
            files = [
                f for f in self._catalog.topics.files if f.view is not None and f.view.kind is kind
            ]
            edition = render(files)
            if await self._current(kind) == edition.rows:
                continue
            await self._warehouse.ensure_freshness()
            await self._ensure_tables(files)
            await self._warehouse.create_database(kind.database)
            await self._warehouse.replace_views(kind.database, edition.specs)
            if await self._current(kind) != edition.rows:
                raise WarehouseError(WarehouseErrorKind.REJECTED, f"{kind.database} 的目录对不上")
            logger.info("%s 换上了 %s", kind.database, [f.code for f in files])
            done.append(kind.database)
        return done

    async def _current(self, kind: ViewKind) -> tuple[tuple[str, str, str], ...]:
        columns = [c.name for c in _CATALOG_COLUMNS]
        found = await self._warehouse.view_rows(kind.database, CATALOG_VIEW, columns)
        return tuple(sorted((str(a), str(b), str(c)) for a, b, c in found))

    async def _ensure_tables(self, files: Sequence[TransformFile]) -> None:
        known = await self._catalog.tables()
        # 逐个：开放给人查的表，只有几张；已经有的只是核对一眼列
        for file in files:
            await self._warehouse.ensure(known[file.code].spec())
