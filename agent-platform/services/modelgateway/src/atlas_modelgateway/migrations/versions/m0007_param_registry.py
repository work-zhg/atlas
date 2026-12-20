"""模型参数改成登记：去掉模型类型，加参数写法（gw_param_style），预置规则搬成数据

Revision ID: m0007
Revises: m0006
Create Date: 2026-12-20

shared/params.py。原来随网关版本发布的预置规则（按「供应商 + 上游模型名」匹配，决定传不传温度、
思考怎么写……）和按名字认向量 / 重排模型都删了，改成：

    gw_model.caps / gw_market_model.caps
        interfaces        支持哪些接口（原来的 kind 列）
        params            登记的参数：key、可选值或范围、默认值
        history_thinking  历史里的思考块带回还是去掉
        off_max_effort    关闭思考时力度最高到多少
    gw_route.param_style / gw_market_model.param_style
        这条线路的参数写法（gw_param_style.code）
    gw_param_style
        写法：通用参数的每个取值写成上游请求里的哪段 JSON；内置 standard、qwen

★ 存量的行为不变：按下面冻结的一份预置规则，给已登记的模型和市场模型写上同样的参数。默认值取原来
  Atlas 一直在发的（思考按需、力度 high）：原来由 Atlas 发，现在由网关按登记补。
  模型的线路匹配到不同规则时按第一条线路（优先级、建立时间）算。
★ 回退：kind 列按 interfaces 的第一个补回；caps 里多出来的字段留着（旧代码不读）。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "m0007"
down_revision: str | Sequence[str] | None = "m0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)
_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

_EFFORTS = ["low", "medium", "high", "xhigh", "max"]
_CLAUDE_5 = {
    "temperature": False,
    "effort": _EFFORTS,
    "thinking": ["adaptive", "off"],
    "off_max_effort": "high",
    "max_output": 128_000,
    "history": "keep",
    "display": True,
}
#: 冻结的预置规则（删掉的 shared/presets.py，2026-12-19 的版本）：(供应商, 上游模型名通配, 规则)
_RULES: list[tuple[str, str, dict[str, Any]]] = [
    ("*", "claude-opus-5*", _CLAUDE_5),
    ("*", "claude-sonnet-5*", _CLAUDE_5),
    (
        "*",
        "claude-fable-5*",
        {
            "temperature": False,
            "effort": _EFFORTS,
            "thinking": ["adaptive"],
            "max_output": 128_000,
            "history": "keep",
            "display": True,
        },
    ),
    (
        "*",
        "claude-haiku-4-5*",
        {
            "temperature": True,
            "temperature_max": 1,
            "thinking": ["budget", "off"],
            "max_output": 64_000,
            "history": "keep",
        },
    ),
    ("*", "deepseek-*", {"temperature": True, "thinking": ["off"], "history": "keep"}),
    ("minimax", "MiniMax-*", {"history": "keep"}),
    ("dashscope", "qwen3*", {"temperature": True, "thinking": ["budget", "off"]}),
]
_RULES.sort(key=lambda r: (r[0] == "*", -len(r[1].replace("*", ""))))

_STANDARD = {
    "anthropic": {
        "thinking": {
            "adaptive": {"thinking": {"type": "adaptive"}},
            "budget": {"thinking": {"type": "enabled", "budget_tokens": "{thinking_budget}"}},
            "off": {"thinking": {"type": "disabled"}},
        },
        "thinking_display": {"*": {"thinking": {"display": "{value}"}}},
        "effort": {"*": {"output_config": {"effort": "{value}"}}},
        "temperature": {"*": {"temperature": "{value}"}},
        "top_p": {"*": {"top_p": "{value}"}},
        "top_k": {"*": {"top_k": "{value}"}},
    },
    "openai": {
        "effort": {"*": {"reasoning_effort": "{value}"}},
        "temperature": {"*": {"temperature": "{value}"}},
        "top_p": {"*": {"top_p": "{value}"}},
    },
    "google": {
        "thinking": {
            "adaptive": {
                "generationConfig": {
                    "thinkingConfig": {"thinkingBudget": -1, "includeThoughts": True}
                }
            },
            "budget": {
                "generationConfig": {
                    "thinkingConfig": {
                        "thinkingBudget": "{thinking_budget}",
                        "includeThoughts": True,
                    }
                }
            },
            "off": {"generationConfig": {"thinkingConfig": {"thinkingBudget": 0}}},
        },
        "temperature": {"*": {"generationConfig": {"temperature": "{value}"}}},
        "top_p": {"*": {"generationConfig": {"topP": "{value}"}}},
        "top_k": {"*": {"generationConfig": {"topK": "{value}"}}},
    },
}
_QWEN = {
    "openai": {
        "thinking": {
            "adaptive": {"enable_thinking": True},
            "budget": {"enable_thinking": True, "thinking_budget": "{thinking_budget}"},
            "off": {"enable_thinking": False},
        }
    }
}
_BUILTIN = [
    (
        "standard",
        "标准",
        "各格式的官方写法：Anthropic 的 thinking / output_config.effort，"
        "OpenAI 的 reasoning_effort，"
        "Google 的 generationConfig.thinkingConfig。OpenAI 格式没有通用的思考开关，不传",
        None,
        _STANDARD,
    ),
    (
        "qwen",
        "通义千问",
        "在标准写法上改：OpenAI 格式的思考开关是 enable_thinking，额度是 thinking_budget",
        "standard",
        _QWEN,
    ),
]


def _style_for(provider: str) -> str:
    return "qwen" if provider == "dashscope" else "standard"


def _rule(provider: str, upstream: str) -> dict[str, Any] | None:
    name = (upstream or "").lower()
    for p, pattern, rule in _RULES:
        if p in ("*", provider) and fnmatchcase(name, pattern.lower()):
            return rule
    return None


def _registered(caps: dict[str, Any], kind: str, rule: dict[str, Any] | None) -> dict[str, Any]:
    out = {k: v for k, v in caps.items() if k != "kind"}
    out["interfaces"] = [kind or "chat"]
    params: list[dict[str, Any]] = []
    if rule is not None:
        thinking = rule.get("thinking") or []
        if thinking:
            default = (
                "adaptive" if "adaptive" in thinking else "budget" if "budget" in thinking else None
            )
            spec: dict[str, Any] = {"key": "thinking", "choices": list(thinking)}
            if default:
                spec["default"] = default
            params.append(spec)
            if "budget" in thinking:
                budget: dict[str, Any] = {"key": "thinking_budget", "default": 16_000}
                params.append(budget)
        if rule.get("effort"):
            params.append({"key": "effort", "choices": list(rule["effort"]), "default": "high"})
        if rule.get("display"):
            params.append({"key": "thinking_display"})
        if rule.get("temperature"):
            temperature: dict[str, Any] = {"key": "temperature"}
            if rule.get("temperature_max") is not None:
                temperature["maximum"] = rule["temperature_max"]
            params.extend([temperature, {"key": "top_p"}, {"key": "top_k"}])
        limit = rule.get("max_output")
        if limit and (not out.get("max_output") or out["max_output"] > limit):
            out["max_output"] = limit
        out["history_thinking"] = rule.get("history", "strip")
        if rule.get("off_max_effort"):
            out["off_max_effort"] = rule["off_max_effort"]
    else:
        out["history_thinking"] = "strip"
    out["params"] = params
    return out


def _caps(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        raw = json.loads(raw or "{}")
    return dict(raw or {})


def upgrade() -> None:
    op.create_table(
        "gw_param_style",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("uuid", sa.Uuid(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("base", sa.String(64), nullable=True),
        sa.Column("templates", _JSON, nullable=False, server_default="{}"),
        sa.Column("builtin", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.String(64), nullable=False, server_default=""),
        sa.Column("updated_by", sa.String(64), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gw_param_style")),
        sa.UniqueConstraint("uuid", name=op.f("uq_gw_param_style_uuid")),
        sa.UniqueConstraint("code", name=op.f("uq_gw_param_style_code")),
    )
    styles = sa.table(
        "gw_param_style",
        sa.column("uuid", sa.Uuid()),
        sa.column("created_at", _TS),
        sa.column("updated_at", _TS),
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("description", sa.Text()),
        sa.column("base", sa.String()),
        sa.column("templates", _JSON),
        sa.column("builtin", sa.Boolean()),
        sa.column("created_by", sa.String()),
        sa.column("updated_by", sa.String()),
    )
    now = datetime.now(UTC)
    op.bulk_insert(
        styles,
        [
            {
                "uuid": uuid.uuid4(),
                "created_at": now,
                "updated_at": now,
                "code": code,
                "name": name,
                "description": description,
                "base": base,
                "templates": templates,
                "builtin": True,
                "created_by": "migration",
                "updated_by": "migration",
            }
            for code, name, description, base, templates in _BUILTIN
        ],
    )

    op.add_column(
        "gw_route",
        sa.Column("param_style", sa.String(64), nullable=False, server_default="standard"),
    )
    op.add_column(
        "gw_market_model",
        sa.Column("param_style", sa.String(64), nullable=False, server_default="standard"),
    )
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE gw_route SET param_style = 'qwen' FROM gw_account "
            "WHERE gw_account.uuid = gw_route.account_uuid AND gw_account.provider = 'dashscope'"
        )
    )
    bind.execute(
        sa.text("UPDATE gw_market_model SET param_style = 'qwen' WHERE provider = 'dashscope'")
    )

    # 模型：第一条线路的供应商 + 上游模型名匹配冻结的规则
    first: dict[Any, tuple[str, str]] = {}
    for model_uuid, provider, upstream in bind.execute(
        sa.text(
            "SELECT r.model_uuid, a.provider, r.upstream_model FROM gw_route r "
            "JOIN gw_account a ON a.uuid = r.account_uuid ORDER BY r.priority, r.created_at"
        )
    ):
        first.setdefault(model_uuid, (provider, upstream))
    update_model = sa.text("UPDATE gw_model SET caps = :caps WHERE id = :id").bindparams(
        sa.bindparam("caps", type_=_JSON)
    )
    for row_id, row_uuid, kind, caps in bind.execute(
        sa.text("SELECT id, uuid, kind, caps FROM gw_model")
    ):
        provider, upstream = first.get(row_uuid, ("", ""))
        caps_out = _registered(_caps(caps), kind, _rule(provider, upstream))
        bind.execute(update_model, {"caps": caps_out, "id": row_id})
    update_market = sa.text("UPDATE gw_market_model SET caps = :caps WHERE id = :id").bindparams(
        sa.bindparam("caps", type_=_JSON)
    )
    for row_id, kind, caps, provider, upstream in bind.execute(
        sa.text("SELECT id, kind, caps, provider, upstream_model FROM gw_market_model")
    ):
        caps_out = _registered(_caps(caps), kind, _rule(provider, upstream))
        bind.execute(update_market, {"caps": caps_out, "id": row_id})

    op.drop_constraint(op.f("ck_gw_model_kind"), "gw_model", type_="check")
    op.drop_column("gw_model", "kind")
    op.drop_constraint(op.f("ck_gw_market_model_kind"), "gw_market_model", type_="check")
    op.drop_column("gw_market_model", "kind")


def _first_interface(caps: dict[str, Any]) -> str:
    listed = caps.get("interfaces")
    if isinstance(listed, list) and listed and listed[0] in ("chat", "embedding", "rerank"):
        return str(listed[0])
    return "chat"


def downgrade() -> None:
    bind = op.get_bind()
    for table in ("gw_model", "gw_market_model"):
        op.add_column(
            table, sa.Column("kind", sa.String(16), nullable=False, server_default="chat")
        )
        for row_id, caps in bind.execute(sa.text(f"SELECT id, caps FROM {table}")):
            bind.execute(
                sa.text(f"UPDATE {table} SET kind = :kind WHERE id = :id"),
                {"kind": _first_interface(_caps(caps)), "id": row_id},
            )
        op.create_check_constraint(
            op.f(f"ck_{table}_kind"), table, "kind IN ('chat','embedding','rerank')"
        )
    op.drop_column("gw_market_model", "param_style")
    op.drop_column("gw_route", "param_style")
    op.drop_table("gw_param_style")
