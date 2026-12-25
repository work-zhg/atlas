from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

logger = logging.getLogger(__name__)

__all__ = ["argument_problems"]

_MAX_PROBLEMS = 5


def argument_problems(schema: Mapping[str, Any], arguments: Mapping[str, Any]) -> list[str]:
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError
    from jsonschema.validators import validator_for

    problems: list[str] = []
    props = schema.get("properties")
    if isinstance(props, Mapping) and "additionalProperties" not in schema:
        extra = sorted(k for k in arguments if k not in props)
        if extra:
            problems.append(f"多了参数定义里没有的字段 {', '.join(extra)}")
    cls = validator_for(schema, default=Draft202012Validator)
    try:
        cls.check_schema(schema)
    except SchemaError as exc:
        logger.warning("MCP 工具的参数定义不合法，跳过参数校验：%s", exc.message)
        return problems
    for error in sorted(cls(schema).iter_errors(dict(arguments)), key=lambda e: list(e.path)):
        where = ".".join(str(p) for p in error.path)
        problems.append(f"{where}：{error.message}" if where else error.message)
    return problems[:_MAX_PROBLEMS]
