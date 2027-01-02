from __future__ import annotations

import asyncio
import builtins
import hashlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Any, Literal, TypeVar
from uuid import UUID

from atlas_engine.contracts import Outcome, ToolEffect
from atlas_engine.contracts.tools import OnBreak, ToolResult, ToolSpec
from atlas_servicekit import affected
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from ..db.models import MemoryUserSetting, ThreadMemory
from ..db.session import fetch_one
from .client import (
    MemoryClient,
    MemoryEntry,
    MemoryRejected,
    MemoryTopic,
    MemoryUnavailable,
    ScopeRef,
)
from .render import render_block, render_topic, render_updates, write_guidance

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..db.models import Thread
    from ..settings import Settings

logger = logging.getLogger(__name__)

__all__ = [
    "FORGET_MEMORY_TOOL",
    "LOAD_MEMORY_TOOL",
    "MEMORY_WRITES",
    "SAVE_MEMORY_TOOL",
    "SOURCE_AGENT",
    "SOURCE_BACKFILL",
    "SOURCE_USER",
    "MemoryRuntime",
    "MemoryTurn",
    "Reopening",
]

LOAD_MEMORY_TOOL = "load_memory"
SAVE_MEMORY_TOOL = "save_memory"
FORGET_MEMORY_TOOL = "forget_memory"
MEMORY_WRITES = frozenset({SAVE_MEMORY_TOOL, FORGET_MEMORY_TOOL})

SOURCE_USER = "user"
SOURCE_AGENT = "agent"
SOURCE_BACKFILL = "backfill"

T = TypeVar("T")

type Reopening = Literal["compaction", "reopened"]

_TOOL_TIMEOUT_S = 60
_UNAVAILABLE = (MemoryUnavailable, MemoryRejected)


class _Known:
    def __init__(self, raw: dict[str, Any] | None = None) -> None:
        self.data: dict[str, dict[str, int]] = {
            str(s): {str(c): int(v) for c, v in (codes or {}).items()}
            for s, codes in (raw or {}).items()
        }

    def get(self, scope: str, code: str) -> int | None:
        return self.data.get(scope, {}).get(code)

    def set(self, scope: str, code: str, version: int) -> None:
        self.data.setdefault(scope, {})[code] = version

    def drop(self, scope: str, code: str) -> None:
        self.data.get(scope, {}).pop(code, None)

    def codes(self, scope: str) -> builtins.set[str]:
        return set(self.data.get(scope, {}))

    def to_json(self) -> dict[str, dict[str, int]]:
        return {s: dict(c) for s, c in self.data.items()}


class MemoryRuntime:
    def __init__(
        self,
        settings: Settings,
        sessionmaker: async_sessionmaker[AsyncSession],
        client: MemoryClient,
    ) -> None:
        self.settings = settings
        self.sessionmaker = sessionmaker
        self.client = client

    def scopes_for(self, owner: UUID) -> list[ScopeRef]:
        return [
            ScopeRef(
                name="user",
                code=self.settings.memory_user_scope,
                key={"uid": str(owner)},
                label="用户",
            )
        ]

    def user_scope(self, owner: UUID) -> ScopeRef:
        return self.scopes_for(owner)[0]

    async def register(self, owner: UUID) -> None:
        # 逐个：记忆作用域目前只有「用户」一个
        for scope in self.scopes_for(owner):
            await self.client.register(scope, owner=owner)

    async def register_thread(self, thread_id: UUID, owner: UUID) -> bool:
        try:
            await self.register(owner)
        except (MemoryUnavailable, MemoryRejected) as exc:
            logger.warning("记忆实例登记失败，本会话暂时不用记忆 thread=%s：%s", thread_id, exc)
            return False
        await self.update_state(thread_id, registered_at=datetime.now(UTC))
        return True

    async def call(self, owner: UUID, fn: Callable[[], Awaitable[T]]) -> T:
        try:
            return await fn()
        except MemoryRejected as exc:
            if exc.code != "NOT_REGISTERED":
                raise
        await self.register(owner)
        return await fn()

    async def state(self, thread_id: UUID) -> ThreadMemory | None:
        async with self.sessionmaker() as session:
            return await fetch_one(session, ThreadMemory, ThreadMemory.thread_uuid == thread_id)

    async def update_state(self, thread_id: UUID, **values: Any) -> None:
        await self._upsert(
            ThreadMemory,
            ThreadMemory.thread_uuid == thread_id,
            values,
            insert={"thread_uuid": thread_id, **values},
        )

    async def _upsert(
        self, model: Any, where: Any, values: dict[str, Any], *, insert: dict[str, Any]
    ) -> None:
        async with self.sessionmaker() as session:
            result = await session.execute(update(model).where(where).values(**values))
            if affected(result):
                await session.commit()
                return
            session.add(model(**insert))
            try:
                await session.commit()
                return
            except IntegrityError:
                await session.rollback()
            await session.execute(update(model).where(where).values(**values))
            await session.commit()

    async def save_known(self, thread_id: UUID, known: dict[str, Any]) -> None:
        await self.update_state(thread_id, known=known)

    async def user_setting(self, user_id: UUID) -> tuple[bool, int]:
        async with self.sessionmaker() as session:
            row = await fetch_one(
                session, MemoryUserSetting, MemoryUserSetting.user_uuid == user_id
            )
        return (row.paused, row.epoch) if row is not None else (False, 0)

    async def bump_epoch(self, user_id: UUID) -> None:
        await self._upsert(
            MemoryUserSetting,
            MemoryUserSetting.user_uuid == user_id,
            {"epoch": MemoryUserSetting.epoch + 1},
            insert={"user_uuid": user_id, "epoch": 1},
        )

    async def set_paused(self, user_id: UUID, paused: bool) -> None:
        await self._upsert(
            MemoryUserSetting,
            MemoryUserSetting.user_uuid == user_id,
            {"paused": paused},
            insert={"user_uuid": user_id, "paused": paused},
        )

    async def turn(
        self,
        thread: Thread,
        *,
        run_id: UUID,
        writable: bool,
        occurred_at: datetime | None,
        reopening: Reopening | None = None,
        writes: int = 0,
    ) -> MemoryTurn | None:
        if thread.memory == "off":
            return None
        owner = thread.created_by_uuid
        scopes = self.scopes_for(owner)
        state = await self.state(thread.thread_uuid)
        _, epoch = await self.user_setting(owner)
        snapshot = dict(state.snapshot or {}) if state is not None else {}
        known = _Known(state.known if state is not None else None)
        stale = self._stale(snapshot, scopes=scopes, epoch=epoch)
        catalogs: dict[str, list[MemoryTopic]] | None = None
        try:
            if state is None or state.registered_at is None:
                await self.register(owner)
                await self.update_state(thread.thread_uuid, registered_at=datetime.now(UTC))
            # 逐个：记忆作用域目前只有「用户」一个
            catalogs = {
                s.name: await self.call(owner, partial(self.client.catalog, s, as_user=owner))
                for s in scopes
            }
            if (reason := stale or reopening) is not None:
                snapshot, known = await self._rebuild(
                    thread, scopes, catalogs, snapshot, known, epoch=epoch, reason=reason
                )
                await self.update_state(
                    thread.thread_uuid, snapshot=snapshot, known=known.to_json()
                )
                logger.info("记忆常驻块已重建 thread=%s 原因=%s", thread.thread_uuid, reason)
        except _UNAVAILABLE as exc:
            logger.warning("记忆暂不可用，沿用上一份快照 thread=%s：%s", thread.thread_uuid, exc)
            catalogs = None
            if stale is not None:
                snapshot = {}

        block = str(snapshot.get("block") or "")
        writable = writable and thread.parent_thread_uuid is None
        if block and writable:
            block += "\n\n" + write_guidance(
                topic_max_chars=self.settings.memory_topic_max_chars,
                max_writes=self.settings.memory_max_writes_per_run,
            )
        return MemoryTurn(
            runtime=self,
            thread=thread,
            owner=owner,
            run_id=run_id,
            scopes=scopes,
            catalogs=catalogs,
            snapshot_catalog={s: dict(c) for s, c in dict(snapshot.get("catalog") or {}).items()},
            known=known,
            block=block,
            epoch=epoch,
            writable=writable,
            occurred_at=occurred_at or datetime.now(UTC),
            writes=writes,
        )

    def _stale(self, snapshot: dict[str, Any], *, scopes: list[ScopeRef], epoch: int) -> str | None:
        if not snapshot:
            return "initial"
        if snapshot.get("scopes") != [s.name for s in scopes]:
            return "scopes"
        if int(snapshot.get("epoch", -1)) != epoch:
            return "user"
        return None

    async def _rebuild(
        self,
        thread: Thread,
        scopes: list[ScopeRef],
        catalogs: dict[str, list[MemoryTopic]],
        old: dict[str, Any],
        known: _Known,
        *,
        epoch: int,
        reason: str,
    ) -> tuple[dict[str, Any], _Known]:
        owner = thread.created_by_uuid
        budget = self.settings.memory_resident_budget_chars
        old_resident = dict(old.get("resident") or {})
        resident_out: dict[str, dict[str, Any]] = {}
        sections = []
        # 逐个：记忆作用域目前只有「用户」一个；一个作用域里变了的主题一次取完
        for scope in scopes:
            shown: dict[str, list[MemoryEntry]] = {}
            demoted: set[str] = set()
            resident = [t for t in catalogs[scope.name] if t.resident]
            versions = {t.code: t.version for t in resident}
            contents = {
                code: [MemoryEntry.of(e) for e in item.get("entries") or []]
                for code, item in dict(old_resident.get(scope.name) or {}).items()
                if versions.get(code) == int(item.get("version", -1))
            }
            changed = [t.code for t in resident if t.code not in contents]
            contents |= await self.client.load_many(scope, changed, as_user=owner)
            for topic in resident:
                entries = contents.get(topic.code)
                if entries is None:
                    continue
                size = sum(len(e.content) for e in entries)
                if size > budget:
                    demoted.add(topic.code)
                    continue
                budget -= size
                shown[topic.code] = entries
            resident_out[scope.name] = {
                code: {
                    "version": next(t.version for t in catalogs[scope.name] if t.code == code),
                    "entries": [e.to_json() for e in entries],
                }
                for code, entries in shown.items()
            }
            sections.append((scope, catalogs[scope.name], shown, demoted))

        fresh = _Known() if reason in ("initial", "compaction") else known
        for scope in scopes:
            current = {t.code for t in catalogs[scope.name]}
            for code in fresh.codes(scope.name) - current:
                fresh.drop(scope.name, code)
            for code, item in resident_out[scope.name].items():
                fresh.set(scope.name, code, int(item["version"]))

        snapshot = {
            "block": render_block(sections),
            "catalog": {s.name: {t.code: t.version for t in catalogs[s.name]} for s in scopes},
            "resident": resident_out,
            "scopes": [s.name for s in scopes],
            "epoch": epoch,
            "built_at": datetime.now(UTC).isoformat(),
        }
        return snapshot, fresh


class _LoadArgs(BaseModel):
    topic: str = Field(description="主题编码，取自主题目录")
    scope: str = Field(default="user", description="作用域：user（用户）")


class _SaveArgs(BaseModel):
    topic: str = Field(description="写到哪个主题（编码）。先从主题目录里选，都不合适才新建")
    content: str = Field(
        description="要记住的一个事实：陈述句，单独拿出来也能看懂，日期写成绝对日期"
    )
    replaces: list[int] = Field(
        default_factory=list,
        description="被这条新事实取代的旧条目编号（#后面的数字）；也可以顺带列出重复、过时的条目",
    )
    topic_description: str | None = Field(
        default=None,
        description="新建主题时必填：这个主题收什么、不收什么。主题已存在时不用给",
    )
    resident: bool | None = Field(
        default=None,
        description="新建主题时：是否常驻（每次对话都用得上的才常驻，如身份、沟通偏好）",
    )
    scope: str = Field(default="user", description="作用域：user（用户）")


class _ForgetArgs(BaseModel):
    numbers: list[int] = Field(description="要遗忘的条目编号（#后面的数字）")
    scope: str = Field(default="user", description="作用域：user（用户）")


@dataclass
class MemoryTurn:
    runtime: MemoryRuntime
    thread: Thread
    owner: UUID
    run_id: UUID
    scopes: list[ScopeRef]
    catalogs: dict[str, list[MemoryTopic]] | None
    snapshot_catalog: dict[str, dict[str, int]]
    known: _Known
    block: str
    epoch: int
    writable: bool
    occurred_at: datetime
    writes: int = 0
    server: _Known = field(default_factory=_Known)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self) -> None:
        for name, topics in (self.catalogs or {}).items():
            for t in topics:
                self.server.set(name, t.code, t.version)

    @property
    def available(self) -> bool:
        return self.catalogs is not None

    @property
    def thread_id(self) -> UUID:
        return self.thread.thread_uuid

    async def refresh(self) -> str | None:
        fresh = await self.runtime.turn(
            self.thread,
            run_id=self.run_id,
            writable=self.writable,
            occurred_at=self.occurred_at,
            reopening="compaction",
            writes=self.writes,
        )
        if fresh is not None:
            self.catalogs = fresh.catalogs
            self.snapshot_catalog = fresh.snapshot_catalog
            self.known = fresh.known
            self.server = fresh.server
            self.block = fresh.block
            self.epoch = fresh.epoch
        return self.block or None

    def reminders(self) -> list[tuple[str, str, str]]:
        if self.catalogs is None:
            return []
        lines: list[str] = []
        for scope in self.scopes:
            current = {t.code for t in self.catalogs.get(scope.name, [])}
            snap = set(self.snapshot_catalog.get(scope.name, {}))
            known = self.known.codes(scope.name)
            for code in sorted(current):
                seen = self.known.get(scope.name, code)
                if seen is not None:
                    if seen != self.server.get(scope.name, code):
                        lines.append(f"{scope.label} · {code}：有更新")
                elif code not in snap:
                    lines.append(f"{scope.label} · {code}：新主题")
            for code in sorted((known | snap) - current):
                lines.append(f"{scope.label} · {code}：已拆分或删除")
        if not lines:
            return []
        text = render_updates(lines)
        return [("memory_updates", hashlib.sha256(text.encode()).hexdigest()[:16], text)]

    def tools(self) -> list[ToolSpec]:
        out = [
            ToolSpec(
                name=LOAD_MEMORY_TOOL,
                description=(
                    "加载一个记忆主题的全部条目。主题目录在系统提示词的 <memory> 里；"
                    "开始一类工作前（例如写 Java 代码前），加载与之相关的主题。"
                    "常驻主题的内容已经在上下文里，不用再加载。"
                ),
                parameters=_LoadArgs,
                call=self._load,
                effect=ToolEffect.READ,
                on_break=OnBreak.RERUN,
                timeout_s=_TOOL_TIMEOUT_S,
            )
        ]
        if self.writable:
            out += [
                ToolSpec(
                    name=SAVE_MEMORY_TOOL,
                    description=(
                        "保存一条关于这位用户的长期记忆（跨会话有效），可同时取代旧条目。"
                        "写之前要看过目标主题的全部条目：没看过或主题有更新时，这次不会写入，"
                        "而是先返回最新内容，请据此判断后再调用。"
                        "写入规则见 <memory> 之后的写入指引。"
                    ),
                    parameters=_SaveArgs,
                    call=self._save,
                    effect=ToolEffect.PLAN,
                    on_break=OnBreak.RERUN,
                    timeout_s=_TOOL_TIMEOUT_S,
                ),
                ToolSpec(
                    name=FORGET_MEMORY_TOOL,
                    description=(
                        "遗忘记忆条目：用户说某条记忆不对、或明确要求忘掉时使用。"
                        "遗忘可以撤销，不是彻底删除。"
                    ),
                    parameters=_ForgetArgs,
                    call=self._forget,
                    effect=ToolEffect.PLAN,
                    on_break=OnBreak.RERUN,
                    timeout_s=_TOOL_TIMEOUT_S,
                ),
            ]
        return out

    def _scope(self, name: str) -> ScopeRef | None:
        return next((s for s in self.scopes if s.name == name), None)

    def _catalog_hint(self, scope: ScopeRef) -> str:
        codes = [t.code for t in (self.catalogs or {}).get(scope.name, [])]
        return "现有主题：" + ("、".join(codes) if codes else "（还没有）")

    async def _remember(self, scope: str, code: str, version: int) -> None:
        self.known.set(scope, code, version)
        await self.runtime.save_known(self.thread_id, self.known.to_json())

    async def _apply(self, scope: ScopeRef, changed: list[dict[str, Any]]) -> None:
        dirty = False
        for c in changed:
            code = str(c["topic"])
            before, after = int(c["version_before"]), int(c["version_after"])
            self.server.set(scope.name, code, after)
            if self.known.get(scope.name, code) == before:
                self.known.set(scope.name, code, after)
                dirty = True
        if dirty:
            await self.runtime.save_known(self.thread_id, self.known.to_json())

    async def _load(self, topic: str, scope: str = "user") -> ToolResult:
        ref = self._scope(scope)
        if ref is None:
            names = "、".join(s.name for s in self.scopes)
            return _not_done(f"没有作用域 {scope}。可用的作用域：{names}")
        try:
            found, entries = await self.runtime.client.load(ref, topic, as_user=self.owner)
        except MemoryRejected as exc:
            return self._rejected(ref, topic, exc)
        except MemoryUnavailable:
            logger.warning("加载记忆主题失败", exc_info=True)
            return ToolResult.failed("记忆服务暂时不可用，这次没能加载。")
        self.server.set(ref.name, found.code, found.version)
        if self.known.get(ref.name, found.code) == found.version:
            return ToolResult(
                f"主题 [{ref.label} · {found.code}] 已在上下文中，没有变化"
                f"（共 {len(entries)} 条）。"
            )
        await self._remember(ref.name, found.code, found.version)
        return ToolResult(render_topic(ref, found, entries))

    def _rejected(self, ref: ScopeRef, topic: str, exc: MemoryRejected) -> ToolResult:
        if exc.code == "TOPIC_GONE":
            into = "、".join(exc.context.get("split_into") or [])
            split = f"为 {into}" if into else "或删除"
            return _not_done(f"主题 {topic} 已被拆分{split}，请改用新的主题。")
        if exc.code == "TOPIC_NOT_FOUND":
            return _not_done(f"没有主题 {topic}。{self._catalog_hint(ref)}")
        logger.warning("记忆服务拒绝了请求：%s %s", exc.code, exc.message)
        return ToolResult.failed(f"记忆服务拒绝了这次操作：{exc.message}")

    async def _guard(self) -> str | None:
        paused, _ = await self.runtime.user_setting(self.owner)
        if paused:
            return "用户已暂停记忆写入，这次没有保存。"
        if self.writes >= self.runtime.settings.memory_max_writes_per_run:
            return f"本轮写入次数已达上限（{self.writes} 次），这次没有保存。"
        return None

    def _idempotency_key(self, *parts: Any) -> str:
        raw = "|".join(str(p) for p in (self.run_id, *parts))
        return "agent:" + hashlib.sha256(raw.encode()).hexdigest()[:40]

    async def _save(
        self,
        topic: str,
        content: str,
        replaces: list[int] | None = None,
        topic_description: str | None = None,
        resident: bool | None = None,
        scope: str = "user",
    ) -> ToolResult:
        ref = self._scope(scope)
        if ref is None:
            return _not_done(f"没有作用域 {scope}。")
        content = (content or "").strip()
        if not content:
            return _not_done("content 不能为空。")
        removes = sorted(set(replaces or []))
        async with self._lock:
            if (refusal := await self._guard()) is not None:
                return _not_done(refusal)
            client = self.runtime.client
            try:
                try:
                    found, entries = await client.load(ref, topic, as_user=self.owner)
                except MemoryRejected as exc:
                    if exc.code != "TOPIC_NOT_FOUND":
                        return self._rejected(ref, topic, exc)
                    described = (topic_description or "").strip()
                    if not described:
                        return _not_done(
                            f"没有主题 {topic}。新建主题要给出 topic_description"
                            f"（说明收什么、不收什么）；{self._catalog_hint(ref)}"
                        )
                    found = await client.create_topic(
                        ref,
                        topic,
                        described,
                        attrs={"resident": bool(resident)},
                        as_user=self.owner,
                    )
                    entries = []
                    self.server.set(ref.name, found.code, found.version)
                    await self._remember(ref.name, found.code, found.version)
                self.server.set(ref.name, found.code, found.version)
                if (kept := _already_saved(entries, content, removes)) is not None:
                    return ToolResult(
                        f"已经记着了：#{kept}（{ref.label} · {found.code}），不用再存一遍。"
                    )
                if self.known.get(ref.name, found.code) != found.version:
                    await self._remember(ref.name, found.code, found.version)
                    return _not_done(
                        "这次没有保存：写入前要先看过该主题的最新内容（本会话还没看过，或之后有更新）。"
                        "当前内容如下，请据此判断是否重复或冲突，再重新调用 save_memory：\n"
                        + render_topic(ref, found, entries)
                    )
                self.writes += 1
                result = await client.write(
                    ref,
                    topic=found.code,
                    content=content,
                    remove=removes,
                    occurred_at=self.occurred_at,
                    source=SOURCE_AGENT,
                    origin={"thread": str(self.thread_id), "run": str(self.run_id)},
                    idempotency_key=self._idempotency_key(ref.name, found.code, content, removes),
                    as_user=self.owner,
                )
            except MemoryRejected as exc:
                return self._rejected(ref, topic, exc)
            except MemoryUnavailable:
                logger.warning("保存记忆失败", exc_info=True)
                return ToolResult.failed("记忆服务暂时不可用，这次没有保存。")

            if result.get("outcome") == "discarded":
                self.known.drop(ref.name, found.code)
                await self.runtime.save_known(self.thread_id, self.known.to_json())
                return _not_done(
                    "这次没有保存：要取代的条目已有更新的信息"
                    f"（{_conflicts(result)}）。请先用 load_memory 重新查看该主题，再判断。"
                )
            await self._apply(ref, list(result.get("changed") or []))
            added = result.get("added") or {}
            removed = list(result.get("removed") or [])
            text = f"已记住 #{added.get('number')}（{ref.label} · {found.code}）"
            if removed:
                text += "，取代了 " + "、".join(f"#{n}" for n in removed)
            size = sum(len(e.content) for e in entries if e.number not in removed) + len(content)
            limit = self.runtime.settings.memory_topic_max_chars
            if size > limit:
                text += (
                    f"。该主题约有 {size} 字，超过了上限 {limit}："
                    "可以合并重复、过时的条目，或拆成更细的主题"
                )
            artifact = {
                "memory": {
                    "action": "saved",
                    "scope": ref.name,
                    "topic": found.code,
                    "number": added.get("number"),
                    "content": content,
                    "removed": removed,
                    "revision": result.get("revision"),
                }
            }
            return ToolResult(text + "。", artifact)

    async def _forget(self, numbers: list[int], scope: str = "user") -> ToolResult:
        ref = self._scope(scope)
        if ref is None:
            return _not_done(f"没有作用域 {scope}。")
        targets = sorted(set(numbers or []))
        if not targets:
            return _not_done("numbers 不能为空。")
        async with self._lock:
            if (refusal := await self._guard()) is not None:
                return _not_done(refusal)
            self.writes += 1
            try:
                result = await self.runtime.client.write(
                    ref,
                    topic=None,
                    content=None,
                    remove=targets,
                    occurred_at=self.occurred_at,
                    source=SOURCE_AGENT,
                    origin={"thread": str(self.thread_id), "run": str(self.run_id)},
                    idempotency_key=self._idempotency_key(ref.name, "forget", targets),
                    as_user=self.owner,
                )
            except MemoryRejected as exc:
                if exc.code == "ENTRY_NOT_FOUND":
                    return _not_done(f"没有条目 #{exc.context.get('number')}。")
                return self._rejected(ref, "", exc)
            except MemoryUnavailable:
                logger.warning("遗忘记忆失败", exc_info=True)
                return ToolResult.failed("记忆服务暂时不可用，这次没有遗忘。")
        if result.get("outcome") == "discarded":
            return _not_done(
                f"这次没有遗忘：这些条目已有更新的信息（{_conflicts(result)}）。"
                "请先用 load_memory 重新查看再判断。"
            )
        await self._apply(ref, list(result.get("changed") or []))
        removed = list(result.get("removed") or [])
        if not removed:
            return ToolResult("这些条目已经被遗忘过了。")
        artifact = {
            "memory": {
                "action": "forgotten",
                "scope": ref.name,
                "removed": removed,
                "revision": result.get("revision"),
            }
        }
        return ToolResult("已遗忘 " + "、".join(f"#{n}" for n in removed) + "。", artifact)


def _conflicts(result: dict[str, Any]) -> str:
    parts = []
    for c in result.get("conflicts") or []:
        cur = f"现在是 #{c['current']}" if c.get("current") else "已被遗忘"
        parts.append(f"#{c['number']} {cur}，时间 {str(c.get('current_at') or '')[:16]}")
    return "；".join(parts)


def _not_done(text: str) -> ToolResult:
    return ToolResult(text, outcome=Outcome.NOT_RUN)


def _already_saved(entries: list[MemoryEntry], content: str, removes: list[int]) -> int | None:
    numbers = {e.number for e in entries}
    if numbers & set(removes):
        return None
    return next((e.number for e in entries if e.content.strip() == content), None)
