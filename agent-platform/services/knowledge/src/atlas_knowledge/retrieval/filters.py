from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from qdrant_client import models

from ..dataset.fields import FieldDef, normalize_value
from ..errors import Invalid
from ..i18n import t

__all__ = ["RetrievalScope", "Scope"]

_OPS = ("eq", "ne", "in", "gt", "gte", "lt", "lte", "range", "exists")
_MAX_DEPTH = 5
_MAX_LEAVES = 30


@dataclass
class Scope:
    as_of: datetime | None = None
    include_superseded: bool = False
    filter: dict[str, Any] | None = None
    extracted: dict[str, Any] | None = None
    notes: dict[str, Any] = field(default_factory=dict)


class RetrievalScope:
    @staticmethod
    def validate(expr: Any, fields: dict[str, FieldDef]) -> dict[str, Any] | None:
        if expr in (None, {}):
            return None
        leaves = 0

        def walk(e: Any, depth: int) -> dict[str, Any]:
            nonlocal leaves
            if not isinstance(e, dict):
                raise Invalid(t("filter.mustBeObject"))
            if depth > _MAX_DEPTH:
                raise Invalid(t("filter.tooDeep"))
            for key in ("and", "or"):
                if key in e:
                    items = e[key]
                    if not isinstance(items, list) or not items:
                        raise Invalid(t("filter.needsList", field=key))
                    return {key: [walk(x, depth + 1) for x in items]}
            leaves += 1
            if leaves > _MAX_LEAVES:
                raise Invalid(t("filter.tooMany"))
            name, op = e.get("field"), e.get("op", "eq")
            if op not in _OPS:
                raise Invalid(t("filter.badOp", op=op))
            f = fields.get(str(name))
            if f is None:
                raise Invalid(t("filter.noField", field=name))
            value = e.get("value")
            if op == "exists":
                return {"field": f.name, "op": op, "value": bool(True if value is None else value)}
            if op == "in":
                if not isinstance(value, list) or not value:
                    raise Invalid(t("filter.inNeedsList"))
                return {"field": f.name, "op": op, "value": normalize_value(f, value)}
            if op in ("gt", "gte", "lt", "lte", "range"):
                if f.type not in ("number", "date"):
                    raise Invalid(t("filter.notComparable", field=f.name))
                bounds = value if op == "range" else {op: value}
                if not isinstance(bounds, dict) or not bounds:
                    raise Invalid(t("filter.rangeObject"))
                if set(bounds) - {"gt", "gte", "lt", "lte"}:
                    raise Invalid(t("filter.rangeKeys"))
                return {
                    "field": f.name,
                    "op": "range",
                    "value": {k: normalize_value(f, v) for k, v in bounds.items()},
                }
            return {"field": f.name, "op": op, "value": normalize_value(f, value)}

        return walk(expr, 0)

    @staticmethod
    def compile(expr: dict[str, Any] | None, fields: dict[str, FieldDef]) -> Any:
        if not expr:
            return None
        if "and" in expr:
            parts = [
                p for p in (RetrievalScope.compile(x, fields) for x in expr["and"]) if p is not None
            ]
            return models.Filter(must=parts) if parts else None
        if "or" in expr:
            parts = [RetrievalScope.compile(x, fields) for x in expr["or"]]
            if any(p is None for p in parts):
                return None
            return models.Filter(should=parts)
        f = fields.get(expr["field"])
        if f is None:
            return None
        key, op, value = f"meta.{f.name}", expr["op"], expr["value"]
        if op == "exists":
            empty = models.IsEmptyCondition(is_empty=models.PayloadField(key=key))
            return models.Filter(must_not=[empty]) if value else models.Filter(must=[empty])
        if op == "range":
            rng: Any = models.DatetimeRange(**value) if f.type == "date" else models.Range(**value)
            return models.FieldCondition(key=key, range=rng)
        if f.type == "number":
            values = value if op == "in" else [value]
            conds: list[models.Condition] = [
                models.FieldCondition(key=key, range=models.Range(gte=v, lte=v)) for v in values
            ]
            cond: Any = conds[0] if len(conds) == 1 else models.Filter(should=conds)
        elif op == "in":
            cond = models.FieldCondition(key=key, match=models.MatchAny(any=value))
        else:
            cond = models.FieldCondition(key=key, match=models.MatchValue(value=value))
        return models.Filter(must_not=[cond]) if op == "ne" else cond

    @staticmethod
    def of(scope: Scope, fields: dict[str, FieldDef]) -> Any:
        must: list[Any] = []
        if scope.as_of is None and not scope.include_superseded:
            must.append(
                models.Filter(
                    must_not=[
                        models.FieldCondition(
                            key="is_current", match=models.MatchValue(value=False)
                        )
                    ]
                )
            )
        t = scope.as_of.timestamp() if scope.as_of else time.time()
        if not scope.include_superseded or scope.as_of is not None:
            must.append(
                models.Filter(
                    should=[
                        models.IsEmptyCondition(is_empty=models.PayloadField(key="valid_from")),
                        models.FieldCondition(key="valid_from", range=models.Range(lte=t)),
                    ]
                )
            )
            must.append(
                models.Filter(
                    should=[
                        models.IsEmptyCondition(is_empty=models.PayloadField(key="valid_to")),
                        models.FieldCondition(key="valid_to", range=models.Range(gt=t)),
                    ]
                )
            )
        for expr in (scope.filter, scope.extracted):
            cond = RetrievalScope.compile(expr, fields)
            if cond is not None:
                must.append(cond)
        return models.Filter(must=must) if must else None
