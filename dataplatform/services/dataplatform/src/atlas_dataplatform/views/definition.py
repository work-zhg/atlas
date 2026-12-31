from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence

from atlas_base import LOCALES, SOURCE_LOCALE, localize
from atlas_dataviews import (
    PLATFORM_VIEWS,
    TENANT_COLUMN,
    ColumnType,
    DataView,
    ViewColumn,
    ViewKind,
    names_someone,
)

from ..catalog import TransformFile
from ..catalog.names import title_of

__all__ = ["definitions", "problems"]

_ENGLISH = "en-US"
_UNSAFE = re.compile(r"""['"\\\x00-\x1f]""")
_TYPES: Mapping[str, ColumnType] = {
    "VARCHAR": ColumnType.TEXT,
    "STRING": ColumnType.TEXT,
    "SMALLINT": ColumnType.NUMBER,
    "INT": ColumnType.NUMBER,
    "BIGINT": ColumnType.NUMBER,
    "DOUBLE": ColumnType.NUMBER,
    "DECIMAL": ColumnType.NUMBER,
    "DATE": ColumnType.DATE,
    "DATETIME": ColumnType.TIME,
}


def definitions(files: Sequence[TransformFile]) -> list[DataView]:
    return [view for file in files if (view := _view(file)) is not None]


def _view(file: TransformFile) -> DataView | None:
    if file.view is None:
        return None
    title = title_of(file)
    return DataView(
        name=file.code,
        kind=file.view.kind,
        title={locale: localize(title, locale) for locale in LOCALES},
        about=file.view.about,
        every=file.view.every,
        date_column=file.date_column,
        columns=tuple(
            ViewColumn(
                c.name,
                _TYPES[c.type.split("(", 1)[0]],
                {SOURCE_LOCALE: c.title, _ENGLISH: c.english},
                {SOURCE_LOCALE: c.unit, _ENGLISH: c.english_unit} if c.unit else {},
            )
            for c in file.columns
        ),
    )


def problems(views: Sequence[DataView]) -> list[str]:
    return [f"{view.name}：{why}" for view in views for why in _wrong(view)]


def _wrong(view: DataView) -> Iterator[str]:
    names = [c.name for c in view.columns]
    if TENANT_COLUMN not in names:
        yield f"缺少企业编号 {TENANT_COLUMN}，不能发布成视图"
    if view.kind is ViewKind.PLATFORM and (told := [n for n in names if names_someone(n)]):
        yield f"平台视图（{PLATFORM_VIEWS}）不能包含人员、部门、智能体、会话：{told}"
    said = [("视图名称", view.title), ("视图说明", view.about)]
    said += [(f"{c.name} 的名称", c.title) for c in view.columns]
    said += [(f"{c.name} 的单位", c.unit) for c in view.columns if c.unit]
    for what, wording in said:
        if missing := [locale for locale in LOCALES if not wording.get(locale)]:
            yield f"{what}缺少 {missing}"
        if any(_UNSAFE.search(text) for text in wording.values()):
            yield f"{what}不能包含直引号、反斜杠和换行"
