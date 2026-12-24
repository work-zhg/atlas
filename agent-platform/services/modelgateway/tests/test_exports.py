"""给数据平台的导出视图：声明的来源表和列模型上都有，敏感的列没放进去。"""

from __future__ import annotations

import re

import export_views
from atlas_modelgateway.db.models import Base
from atlas_modelgateway.exports import EXPORTS
from atlas_modelgateway.shared.kernel import ErrorCategory


def test_views_match_the_declaration() -> None:
    # 调用记录的唯一索引带着分区键 started_at；call_uuid 是写入时生成的 uuid，本身不会重复
    known = [p for p in export_views.problems(EXPORTS, Base.metadata) if "可能重复" in p]
    assert export_views.problems(EXPORTS, Base.metadata) == known
    assert [p.split("：")[0] for p in known] == ["model_call"]


def test_no_secrets_exported() -> None:
    sources = {c.expr or c.name for v in EXPORTS for c in v.columns}
    hidden = {"secret", "secret_kms", "secret_digest", "secret_tail", "prev_digest"}
    assert not sources & (hidden | {"attempts", "price", "notes"})


def test_every_error_category_has_a_readable_name() -> None:
    """报表里直接显示它：新加一种类别没起名字，这里就报错。"""
    column = next(c for v in EXPORTS for c in v.columns if c.name == "error_name")
    names = dict(re.findall(r"WHEN '([^']*)' THEN '([^']*)'", column.expr or ""))
    assert names == {c.value: c.label for c in ErrorCategory}
    assert not set(names) & set(names.values())
