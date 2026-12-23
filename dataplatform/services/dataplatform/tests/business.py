"""业务库：六张导出视图，形状和真的业务系统一样（表是简化的）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from atlas_dataexport import ExportColumn as C
from atlas_dataexport import ExportView, OnMissing, ReadMode, publish
from atlas_dataplatform.catalog import SourceSpec
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

TENANT = C("tenant_uuid", "企业编号")

VIEWS = (
    ExportView(
        "model_call", "模型调用", "每调用一次模型一行。", "model_call",
        (
            TENANT, C("call_uuid", "调用编号"), C("started_at", "开始时间"),
            C("key_uuid", "密钥编号"), C("session_key", "会话编号"), C("model", "模型"),
            C("status", "结果"), C("error_category", "失败原因代码"),
            C("error_name", "失败原因", expr="error_category"),
            C("first_content_ms", "首字耗时", "毫秒"), C("duration_ms", "总耗时", "毫秒"),
            C("input_tokens", "输入 token", "个"), C("cache_write_tokens", "写入缓存", "个"),
            C("cache_hit_tokens", "命中缓存", "个"), C("output_tokens", "输出 token", "个"),
            C("cost", "费用", "元"),
        ),
        ("call_uuid",), ReadMode.APPEND, "started_at", OnMissing.KEEP,
    ),
    ExportView(
        "api_key", "调用密钥", "每把密钥是谁的。", "api_key",
        (TENANT, C("key_uuid", "密钥编号"), C("user_uuid", "人员编号"),
         C("client_type", "客户端类型"), C("client_code", "客户端编号")),
        ("key_uuid",), ReadMode.SNAPSHOT,
    ),
    ExportView(
        "thread", "会话", "会话是谁建的。", "thread",
        (TENANT, C("thread_uuid", "会话编号"), C("created_by_uuid", "建会话的人")),
        ("thread_uuid",), ReadMode.SNAPSHOT,
    ),
    ExportView(
        "agent", "智能体", "智能体叫什么。", "agent",
        (TENANT, C("agent_uuid", "智能体编号"), C("agent_name", "智能体")),
        ("agent_uuid",), ReadMode.SNAPSHOT,
    ),
    ExportView(
        "user", "人员", "人在哪个部门。", "person",
        (TENANT, C("user_uuid", "人员编号"), C("user_name", "姓名"),
         C("user_type", "人员类型"), C("dept_uuid", "部门编号")),
        ("user_uuid",), ReadMode.SNAPSHOT,
    ),
    ExportView(
        "dept", "部门", "部门叫什么。", "dept",
        (TENANT, C("dept_uuid", "部门编号"), C("dept_name", "部门")),
        ("dept_uuid",), ReadMode.SNAPSHOT,
    ),
)  # fmt: skip

_DDL = """
DROP SCHEMA IF EXISTS export CASCADE;
DROP TABLE IF EXISTS model_call, api_key, thread, agent, person, dept;
CREATE TABLE model_call (
  tenant_uuid uuid, call_uuid uuid, started_at timestamptz, key_uuid uuid, session_key text,
  model varchar(128), status text, error_category text, first_content_ms int, duration_ms int,
  input_tokens int, cache_write_tokens int, cache_hit_tokens int, output_tokens int,
  cost numeric(18, 6));
CREATE TABLE api_key (tenant_uuid uuid, key_uuid uuid, user_uuid uuid, client_type text,
  client_code text, secret text);
CREATE TABLE thread (tenant_uuid uuid, thread_uuid uuid, created_by_uuid uuid, title text);
CREATE TABLE agent (tenant_uuid uuid, agent_uuid uuid, agent_name text);
CREATE TABLE person (tenant_uuid uuid, user_uuid uuid, user_name text, user_type text,
  dept_uuid uuid, phone text);
CREATE TABLE dept (tenant_uuid uuid, dept_uuid uuid, dept_name text);
"""
ACCOUNT, PASSWORD = "atlas_export_test", "reader-pw-1"


class Business:
    """一个业务库：建表、开导出视图、造数据。"""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        url = engine.url
        self.spec = SourceSpec(
            "modelgateway",
            url.host or "localhost",
            url.port or 5432,
            url.database or "",
            ACCOUNT,
            PASSWORD,
        )

    async def execute(self, sql: str, *rows: dict[str, Any]) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(text(sql), list(rows) or None)

    async def reset(self) -> None:
        async with self.engine.begin() as conn:
            # 逐个：asyncpg 一次只收一条语句
            for sql in filter(str.strip, _DDL.split(";")):
                await conn.exec_driver_sql(sql)
            await conn.exec_driver_sql(
                f"DO $$ BEGIN CREATE ROLE {ACCOUNT} LOGIN PASSWORD '{PASSWORD}'; "
                "EXCEPTION WHEN duplicate_object THEN NULL; END $$"
            )
        await self.publish(VIEWS)

    async def publish(self, views: tuple[ExportView, ...]) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(publish, views)
            await conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA export TO {ACCOUNT}")
            await conn.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA export TO {ACCOUNT}")

    async def call(self, at: datetime, **values: Any) -> None:
        row = {
            "tenant_uuid": None, "call_uuid": None, "key_uuid": None, "session_key": None,
            "model": "qwen", "status": "ok", "error_category": None, "first_content_ms": 100,
            "duration_ms": 1000, "input_tokens": 10, "cache_write_tokens": 0,
            "cache_hit_tokens": 0, "output_tokens": 5, "cost": 0,
        } | values  # fmt: skip
        names = ", ".join(row)
        marks = ", ".join(f":{n}" for n in row)
        await self.execute(
            f"INSERT INTO model_call (started_at, {names}) VALUES (:at, {marks})", {"at": at} | row
        )
