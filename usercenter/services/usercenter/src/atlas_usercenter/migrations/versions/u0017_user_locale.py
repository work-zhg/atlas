"""每个用户的语言和时区；应用、菜单、操作码、角色、数据编码的各语言名字；登录失败原因的 key

Revision ID: u0017_user_locale
Revises: u0016_app_blocklist
Create Date: 2026-12-29

· 空 = 还没登录过：第一次登录时按登录页的语言和浏览器的时区填上。
· 已有的员工账号一律填简体中文、Asia/Shanghai，看到的和以前一样。
· translations：{"en-US": {"name": …}}；没填的显示中文。平台自带的系统按编码补上英文名，运营人员改过
  中文名的也补（编码的意思不会变）；用户中心、运营中心的由它们自己启动时写。
· uc_login_log.reason_text：key 和变量，看的时候再翻译；以前的记录没有，照原样显示 reason 里的中文。
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "u0017_user_locale"
down_revision: str | Sequence[str] | None = "u0016_app_blocklist"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


TRANSLATED = ("uc_app", "uc_operation", "uc_menu", "uc_role", "uc_data_type")

APPS = {
    "atlas": "Atlas",
    "coderepo": "Code Repository",
    "dataplatform": "Data Platform",
    "logquery": "Log Search",
    "mcp-gateway": "MCP Gateway",
    "memory": "Memory",
    "message": "Messaging",
    "model-gateway": "Model Platform",
    "monitoring": "Monitoring",
    "report": "Reports",
    "skill": "Skills",
    "teamflow": "AI TeamFlow",
    "wiki": "Wiki",
}
OPERATIONS = {
    "atlas chat:use": ("Chats", "Use chats"),
    "atlas agent:create": ("Agents", "Create agents"),
    "atlas kb:create": ("Knowledge bases", "Create knowledge bases"),
    "atlas settings:manage": ("Organization", "Organization settings"),
    "mcp-gateway mcp:manage": (
        "MCP services",
        "Register and disable MCP services, edit connections and tools, and manage API keys",
    ),
    "message message:manage": ("Messages", "Manage bots and view message history"),
    "model-gateway model:manage": (
        "Models",
        "Register, edit, and delete models; grant private models; manage client keys",
    ),
    "report report:manage": ("Reports", "Manage data sources, datasets, metrics, and dashboards"),
    "skill skill:upload": ("Skills", "Upload skills"),
    "skill skill:review": ("Skills", "Review skills (review, disable, take down, recheck)"),
    "skill audit:view": ("System", "View the audit log"),
    "teamflow team:create": ("Teams", "Create teams"),
    "teamflow team:config": (
        "Teams",
        "Team settings (members, digital employees, notification channels)",
    ),
    "teamflow flow:config": (
        "Flows",
        "Flow settings (templates, projects, role assignments)",
    ),
    "teamflow process:run": ("Flows", "Start, run, review, upload to, and stop flows"),
    "teamflow process:view": ("Flows", "View flows, flow workspaces, and history"),
    "wiki project:create": ("Projects", "Create projects"),
}
MENUS = {
    "atlas chat": "Chats",
    "atlas agents": "Agents",
    "atlas memories": "Memories",
    "atlas knowledge": "Knowledge bases",
}
DATA_TYPES = {
    "AtlasAgent": "Agents",
    "AtlasKnowledgeBase": "Knowledge bases",
    "CodeRepoInstance": "Code repository instances",
    "FlowMarket": "Flow market",
    "McpServer": "MCP services",
    "McpTool": "MCP tools",
    "MemoryUser": "Memories: users",
    "Model": "Models",
    "ReportDataset": "Report datasets",
    "Team": "Teams",
    "WikiProject": "Wiki projects",
}
ROLES = {
    "ATLAS_MEMBER": "Member",
    "ATLAS_BUILDER": "Builder",
    "ATLAS_ADMIN": "Administrator",
    "MCP_ADMIN": "MCP administrator",
    "MODEL_ADMIN": "Model administrator",
    "SKILL_AUTHOR": "Skill author",
    "SKILL_ADMIN": "Skill administrator",
    "TF_TEAM_ADMIN": "Team administrator",
    "TF_TEAM_MEMBER": "Team member",
}


def _fill(statement: str, names: dict[str, dict[str, str]]) -> None:
    op.execute(sa.text(statement).bindparams(names=json.dumps(names)))


def _english_names() -> None:
    def called(names: dict[str, str]) -> dict[str, dict[str, str]]:
        return {code: {"name": name} for code, name in names.items()}

    _fill(
        """
        UPDATE uc_app AS o SET translations = jsonb_build_object('en-US', n.value)
          FROM jsonb_each(CAST(:names AS jsonb)) AS n
         WHERE o.code = n.key
        """,
        called(APPS),
    )
    for table, names in (
        ("uc_operation", {c: {"module": m, "name": n} for c, (m, n) in OPERATIONS.items()}),
        ("uc_menu", called(MENUS)),
    ):
        _fill(
            f"""
            UPDATE {table} AS o SET translations = jsonb_build_object('en-US', n.value)
              FROM uc_app AS a, jsonb_each(CAST(:names AS jsonb)) AS n
             WHERE a.uuid = o.app_uuid AND n.key = a.code || ' ' || o.code
            """,
            names,
        )
    _fill(
        """
        UPDATE uc_data_type AS o SET translations = jsonb_build_object('en-US', n.value)
          FROM jsonb_each(CAST(:names AS jsonb)) AS n
         WHERE o.code = n.key
        """,
        called(DATA_TYPES),
    )
    _fill(
        """
        UPDATE uc_role AS o SET translations = jsonb_build_object('en-US', n.value)
          FROM jsonb_each(CAST(:names AS jsonb)) AS n
         WHERE o.code = n.key AND o.tenant_uuid IS NULL
        """,
        called(ROLES),
    )


def upgrade() -> None:
    op.add_column("uc_user", sa.Column("locale", sa.String(length=16), nullable=True))
    op.add_column("uc_user", sa.Column("timezone", sa.String(length=64), nullable=True))
    op.execute(
        "UPDATE uc_user SET locale = 'zh-CN', timezone = 'Asia/Shanghai' WHERE user_type = 'human'"
    )
    op.add_column("uc_login_log", sa.Column("reason_text", JSONB(), nullable=True))
    for table in TRANSLATED:
        op.add_column(table, sa.Column("translations", JSONB(), nullable=True))
    _english_names()


def downgrade() -> None:
    for table in reversed(TRANSLATED):
        op.drop_column(table, "translations")
    op.drop_column("uc_login_log", "reason_text")
    op.drop_column("uc_user", "timezone")
    op.drop_column("uc_user", "locale")
