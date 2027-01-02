from __future__ import annotations

import contextlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import takewhile
from typing import Any
from uuid import UUID

from atlas_base import LOCALES, SOURCE_LOCALE, AppError, Text, localize, speaking, utcnow, uuid7
from atlas_engine.runtime import extract_text
from atlas_servicekit import Sessions
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..approval import ApprovalService
from ..auth.agent_access import AgentAccess
from ..auth.owner import OwnerIdentity
from ..auth.principal import Principal
from ..auth.service import language_of
from ..auth.uc import UCClient
from ..db.models import (
    Agent,
    AgentBot,
    AgentVersion,
    Approval,
    BotConversation,
    BotInbox,
    Run,
    Thread,
)
from ..db.session import fetch_one
from ..domain.run_executor import RunExecutor
from ..errors import Conflict, ThreadLocked
from ..i18n import t
from ..memory import MemoryRuntime
from ..redisx import get_redis_component, shared_events_redis, shared_notices, shared_redis
from ..repositories.ledger import LedgerRepository
from ..repositories.pending_input import PendingInputRepository
from ..schemas.run import RunCreate
from ..schemas.thread import ThreadCreate
from ..services.interjection import Interjections
from ..services.run import RunService
from ..services.thread import ThreadService
from ..settings import Settings
from ..stream.relay import EventRelay
from .client import (
    Button,
    MessageClient,
    MessageRejected,
    MessageUnavailable,
    message_client,
)
from .live import LiveText
from .news import Expected
from .questions import parse_answer, question_text

__all__ = ["SOURCE_APP", "Again", "BotConversations"]

logger = logging.getLogger(__name__)

SOURCE_APP = "message"

STOP = t("bot.stop")
RESET = t("bot.newChat")

_UNREAD = {
    "picture": t("bot.picture"),
    "audio": t("bot.audio"),
    "video": t("bot.video"),
    "file": t("bot.file"),
    "other": t("bot.otherContent"),
}

_QUIET_S = 2.0
_GATHER_S = 5.0
_BUSY_S = 10.0
_POLL_MIN_S, _POLL_MAX_S = 1.0, 30.0
_LIVE_IDLE_S = 3.0
_MAX_ATTEMPTS = 5

_TERMINAL = frozenset({"succeeded", "failed", "cancelled", "interrupted"})


def _means(m: BotInbox, command: Text) -> bool:
    return m.text.casefold() in {command.to(locale).casefold() for locale in LOCALES}


def _is_command(m: BotInbox) -> bool:
    return _means(m, STOP) or _means(m, RESET)


@dataclass(frozen=True)
class Again:
    after_s: float
    expected: Expected | None = None


class BotConversations:
    def __init__(
        self,
        sessions: Sessions,
        settings: Settings,
        uc: UCClient,
        executor: RunExecutor,
        memory: MemoryRuntime | None,
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._uc = uc
        self._executor = executor
        self._memory = memory

    async def step(self, conversation_uuid: UUID) -> Again | None:
        async with self._sessions() as session:
            c = await fetch_one(
                session, BotConversation, BotConversation.conversation_uuid == conversation_uuid
            )
            if c is None:
                return None
            step = _Step(self, session, c, message_client(self._settings))
            try:
                with speaking(await step.language()):
                    again = await step.go()
            except MessageRejected as exc:
                if exc.status_code != 404:
                    raise
                logger.info("会话 %s 已经没有了，不再处理", c.chat_uuid)
                await step.roll_back()
                await step.abandon()
                again = None
            c.attempts = 0
            await session.commit()
            return None if again is None else Again(again, step.expected)

    async def failed(self, conversation_uuid: UUID) -> float:
        async with self._sessions() as session:
            c = await fetch_one(
                session, BotConversation, BotConversation.conversation_uuid == conversation_uuid
            )
            if c is None:
                return _POLL_MAX_S
            c.attempts += 1
            if c.attempts >= _MAX_ATTEMPTS and c.run_uuid is None:
                step = _Step(self, session, c, message_client(self._settings))
                with speaking(await step.language()):
                    await step.give_up()
                c.attempts = 0
            attempts = c.attempts
            await session.commit()
            return min(5.0 * 2**attempts, 300.0)


class _Step:
    def __init__(
        self,
        owner: BotConversations,
        session: AsyncSession,
        c: BotConversation,
        client: MessageClient,
    ) -> None:
        self._o = owner
        self._session = session
        self._c = c
        self._client = client
        self._relay = EventRelay(shared_events_redis())
        self._live = LiveText(shared_redis(), self._relay)
        self._text_in_s = 0.0
        self.expected: Expected | None = None

    async def language(self) -> str:
        c = self._c
        used = None
        if c.run_uuid is not None:
            used = await self._session.scalar(select(Run.locale).where(Run.run_uuid == c.run_uuid))
        return used or SOURCE_LOCALE

    async def _language_of(self, uid: UUID) -> str:
        known = await language_of(self._session, uid)
        if known is not None:
            return known
        with contextlib.suppress(AppError):
            return (await self._principal(uid)).locale
        return SOURCE_LOCALE

    async def go(self) -> float | None:
        c = self._c
        agent = await self._session.scalar(
            select(Agent)
            .join(AgentBot, AgentBot.agent_uuid == Agent.agent_uuid)
            .where(AgentBot.bot_uuid == c.bot_uuid)
        )
        if agent is None:
            await self.abandon()
            return None
        inbox = await self._inbox()
        if c.run_uuid is not None:
            return await self._follow(c.run_uuid, inbox)
        if c.batch_uuid is not None:
            batch = [m for m in inbox if m.batch_uuid == c.batch_uuid]
            return await self._open(agent, batch)
        if not inbox:
            return None
        return await self._begin(agent, inbox)

    async def _begin(self, agent: Agent, inbox: Sequence[BotInbox]) -> float:
        c, head = self._c, inbox[0]
        if _means(head, STOP):
            await self._reply(head, "stop", t("bot.nothingRunning"))
            return await self._done([head])
        if _means(head, RESET):
            self._new_thread()
            await self._reply(head, "reset", t("bot.newChatStarted"))
            return await self._done([head])
        if head.skipped:
            await self._tell_unread(head)
        if not head.text:
            return await self._done([head])
        if c.chat_kind == "group" and not agent.acts_as_itself:
            await self._reply(head, "group", t("bot.notInGroups"))
            return await self._done([head])

        def together(m: BotInbox) -> bool:
            same = m.uid == head.uid and not _is_command(m)
            return same and bool(m.text) and (m is head or not m.skipped)

        batch = list(takewhile(together, inbox))
        now = utcnow()
        quiet = _QUIET_S - (now - inbox[-1].received_at).total_seconds()
        most = _GATHER_S - (now - head.received_at).total_seconds()
        if len(batch) == len(inbox) and min(quiet, most) > 0:
            return min(quiet, most)
        c.batch_uuid = uuid7()
        for m in batch:
            m.batch_uuid = c.batch_uuid
        await self._session.commit()
        return await self._open(agent, batch)

    async def _open(self, agent: Agent, batch: Sequence[BotInbox]) -> float:
        c = self._c
        if not batch:
            c.batch_uuid = None
            return 0.0
        assert c.batch_uuid is not None
        run = await self._opened(c.batch_uuid)
        if run is None:
            head = batch[0]
            try:
                run = await self._create(agent, head.uid, batch, c.batch_uuid)
            except ThreadLocked:
                raise
            except AppError as exc:
                if exc.status_code >= 500:
                    raise
                await self.roll_back(batch)
                await self._reply(head, "refused", exc.message)
                c.batch_uuid = None
                return await self._done(batch)
        c.run_uuid, c.batch_uuid = run, None
        c.told, c.asking, c.live, c.last_at = [], None, None, utcnow()
        await self._done(batch)
        return 0.0

    async def _opened(self, batch_uuid: UUID) -> UUID | None:
        found: UUID | None = await self._session.scalar(
            select(Run.run_uuid).where(Run.run_uuid == batch_uuid)
        )
        return found

    async def _create(
        self, agent: Agent, uid: UUID, batch: Sequence[BotInbox], batch_uuid: UUID
    ) -> UUID:
        o, c = self._o, self._c
        principal = await self._principal(uid)
        await AgentAccess(o._uc).require_use(principal, agent)
        if c.thread_uuid is None or await self._stale(agent, uid):
            self._new_thread()
            thread = await ThreadService(
                self._session, o._settings, uc=o._uc, memory=o._memory
            ).create(
                ThreadCreate(
                    agent_id=agent.agent_uuid, memory="on" if c.chat_kind == "single" else "off"
                ),
                principal=principal,
            )
            c.thread_uuid, c.uid = thread.id, uid
            await self._session.commit()
        assert c.thread_uuid is not None
        with speaking(principal.locale):
            accepted = await self._runs().create(
                c.thread_uuid,
                RunCreate(content=self._worded(batch)),
                idempotency_key=None,
                run_id=batch_uuid,
                initiator=uid,
                auth_uid=uid,
                timezone=principal.timezone,
            )
        return accepted.run_id

    def _worded(self, batch: Sequence[BotInbox]) -> list[dict[str, Any]]:
        said = "\n".join(m.text for m in batch if m.text)
        if self._c.chat_kind == "group":
            who = batch[0].sender_name or t("bot.someone")
            said = localize(t("bot.saidBy", who=who, said=said))
        return [{"type": "text", "text": said}]

    def _runs(self) -> RunService:
        o = self._o
        return RunService(self._session, get_redis_component().events, o._settings, o._executor)

    async def _stale(self, agent: Agent, uid: UUID) -> bool:
        c = self._c
        idle = timedelta(hours=self._o._settings.bot_idle_hours)
        if c.last_at is not None and utcnow() - c.last_at > idle:
            return True
        if c.chat_kind == "single" and c.uid != uid:
            return True
        thread = await fetch_one(self._session, Thread, Thread.thread_uuid == c.thread_uuid)
        return thread is None or thread.status != "active" or thread.agent_uuid != agent.agent_uuid

    async def _principal(self, uid: UUID) -> Principal:
        o = self._o
        return await OwnerIdentity(self._session, o._settings, o._uc, caller_app=SOURCE_APP).of(uid)

    def _new_thread(self) -> None:
        c = self._c
        c.thread_uuid = c.uid = c.last_at = None

    async def _follow(self, run_uuid: UUID, inbox: Sequence[BotInbox]) -> float | None:
        c = self._c
        since = await self._relay.tip(c.thread_uuid) if c.thread_uuid is not None else None
        again = await self._progress(run_uuid, inbox)
        if since is not None and c.thread_uuid is not None and c.run_uuid is not None:
            text_in_s = None if (c.live or {}).get("off") else self._text_in_s
            self.expected = Expected(c.thread_uuid, run_uuid, since, text_in_s)
        return again

    async def _progress(self, run_uuid: UUID, inbox: Sequence[BotInbox]) -> float | None:
        c = self._c
        run = await fetch_one(self._session, Run, Run.run_uuid == run_uuid)
        if run is None:
            if self._live_key() is not None:
                await self._say(
                    run_uuid, f"run:{run_uuid}:gone", t("bot.endedTitle"), t("bot.chatDeleted")
                )
            return self._close()
        if run.status in _TERMINAL:
            await self._finish(run)
            return self._close()
        pending = list(
            await self._session.scalars(
                select(Approval)
                .join(Run, Run.run_uuid == Approval.run_uuid)
                .where(
                    or_(Run.run_uuid == run_uuid, Run.root_run_uuid == run_uuid),
                    Approval.status == "pending",
                )
                .order_by(Approval.id)
            )
        )
        question = next((a for a in pending if a.kind == "question"), None)
        if question is None:
            await self._interject(run, inbox)
        stops = [m for m in inbox if _means(m, STOP)]
        if stops:
            with contextlib.suppress(Conflict):
                await self._runs().cancel(run_uuid)
            await self._done(stops)
            return _POLL_MIN_S
        # 逐个：一轮里同时要批准的只有几件，每件各发一条
        for a in pending:
            if a.kind != "question":
                await self._tell(
                    run_uuid,
                    f"approval:{a.approval_uuid}",
                    t("bot.approvalTitle"),
                    t("bot.approval", reason=a.grounds or a.tool_name),
                    self._button(t("bot.handle")),
                )
        if question is not None:
            return await self._ask(run_uuid, question, inbox)
        c.asking = None
        waited = (utcnow() - run.created_at).total_seconds()
        again = min(max(waited / 20, _POLL_MIN_S), _POLL_MAX_S)
        if pending:
            return again
        live = await self._write_live(run_uuid)
        if live is not None:
            return live
        if waited >= _BUSY_S:
            await self._tell(
                run_uuid,
                f"run:{run_uuid}:busy",
                t("bot.busyTitle"),
                t("bot.busy"),
            )
        return again

    async def _interject(self, run: Run, inbox: Sequence[BotInbox]) -> None:
        its_own = (m for m in inbox if m.uid == run.created_by_uuid)
        said = list(takewhile(lambda m: not _is_command(m), its_own))
        if not said or await self._takes_no_interjection(run):
            return
        head = said[0]
        refused = await self._refused(head.uid)
        if refused is not None:
            await self._reply(head, "refused", refused)
            await self._done(said)
            return
        # 逐个：连着说的几句里带了图片、文件的，各回一条
        for m in said:
            if m.skipped:
                await self._tell_unread(m)
        if not any(m.text for m in said):
            await self._done(said)
            return
        content = self._worded(said)
        self._mark(said)
        taken = None
        with contextlib.suppress(Conflict):
            taken = await Interjections(self._session).add(
                run.thread_uuid, content, by=head.uid, key=str(head.inbox_uuid)
            )
        if taken is None:
            await self.roll_back([*said, run])

    async def _takes_no_interjection(self, run: Run) -> bool:
        spec = await self._session.scalar(
            select(AgentVersion.spec).where(
                AgentVersion.agent_version_uuid == run.agent_version_uuid
            )
        )
        return spec is None or spec.get("kind") == "cli"

    async def _write_live(self, run_uuid: UUID) -> float | None:
        c = self._c
        live = c.live or {"n": 0}
        if live.get("off") or c.thread_uuid is None:
            return None
        text = await self._live.read(c.thread_uuid, run_uuid)
        if live.get("sent") == len(text):
            return _LIVE_IDLE_S
        key = f"run:{run_uuid}:live:{live['n']}"
        try:
            wait_s = await self._client.write_live(c.chat_uuid, key, text)
        except MessageUnavailable:
            self._text_in_s = _LIVE_IDLE_S
            return _LIVE_IDLE_S
        if wait_s is None:
            c.live = {**live, "key": key, "off": True}
            return None
        c.live = {"n": live["n"], "key": key, "sent": len(text)}
        self._text_in_s = wait_s
        return wait_s

    def _live_key(self) -> str | None:
        return (self._c.live or {}).get("key")

    async def _say(
        self,
        run_uuid: UUID,
        key: str,
        title: str,
        text: str,
        button: Button | None = None,
        *,
        whole: bool = False,
    ) -> None:
        c = self._c
        live = self._live_key()
        streaming = live is not None and not (c.live or {}).get("off")
        if streaming and not whole and c.thread_uuid is not None:
            before = await self._live.read(c.thread_uuid, run_uuid)
            text = f"{before}\n\n{localize(text)}" if before else text
        await self._client.send(c.chat_uuid, key, title=title, text=text, button=button, live=live)
        if streaming and c.live is not None:
            await self._live.forget(run_uuid)
            c.live = {"n": c.live["n"] + 1}
        elif c.live is not None:
            c.live = {"n": c.live["n"], "off": True}

    async def _ask(self, run_uuid: UUID, a: Approval, inbox: Sequence[BotInbox]) -> float:
        c = self._c
        questions = a.args["questions"]
        state = c.asking
        if state is None or state["approval"] != str(a.approval_uuid):
            state = {"approval": str(a.approval_uuid), "asked_at": None, "answers": []}
        answers = list(state["answers"])
        asked_at = state["asked_at"]
        if asked_at is not None:
            since = datetime.fromisoformat(asked_at)
            reply = next((m for m in inbox if m.received_at > since and self._may_answer(m)), None)
            if reply is None:
                waited = (utcnow() - since).total_seconds()
                return min(max(waited / 20, _POLL_MIN_S), _POLL_MAX_S)
            refused = await self._refused(reply.uid)
            if refused is not None:
                await self._reply(reply, "refused", refused)
                return await self._done([reply])
            answers.append(parse_answer(questions[len(answers)], reply.text))
            if len(answers) == len(questions):
                c.asking = None
                self._mark([reply])
                with contextlib.suppress(Conflict):
                    await ApprovalService(
                        self._session, listener=self._o._executor, notices=shared_notices()
                    ).decide(a.approval_uuid, "approved", by=reply.uid, answers=answers)
                return _POLL_MIN_S
            self._mark([reply])
        n = len(answers)
        await self._say(
            run_uuid,
            f"ask:{a.approval_uuid}:{n}",
            t("bot.questionTitle"),
            question_text(questions[n], n + 1, len(questions)),
        )
        c.asking = {
            "approval": str(a.approval_uuid),
            "asked_at": utcnow().isoformat(),
            "answers": answers,
        }
        return _POLL_MIN_S

    def _may_answer(self, m: BotInbox) -> bool:
        return bool(m.text) and (self._c.chat_kind == "group" or m.uid == self._c.uid)

    async def _refused(self, uid: UUID) -> str | None:
        agent = await self._session.scalar(
            select(Agent)
            .join(Thread, Thread.agent_uuid == Agent.agent_uuid)
            .where(Thread.thread_uuid == self._c.thread_uuid)
        )
        if agent is None:
            return t("bot.agentGone")
        try:
            await AgentAccess(self._o._uc).require_use(await self._principal(uid), agent)
        except AppError as exc:
            if exc.status_code >= 500:
                raise
            return exc.message
        return None

    async def _finish(self, run: Run) -> None:
        if run.status == "succeeded":
            text = await self._answer(run.run_uuid)
            title, button = t("bot.answerTitle"), None
            if not text:
                text, button = t("bot.doneNoText"), self._button(t("bot.view"))
        elif run.status == "cancelled":
            title, text, button = t("bot.stoppedTitle"), t("bot.stopped"), None
        else:
            title, text = t("bot.failedTitle"), t("bot.failed")
            button = self._button(t("bot.seeReason"))
        if run.status != "succeeded":
            text = await self._with_unheard(run, text)
        await self._say(
            run.run_uuid,
            f"run:{run.run_uuid}:end",
            title,
            text,
            button,
            whole=run.status == "succeeded",
        )

    async def _with_unheard(self, run: Run, text: str) -> str:
        inputs = PendingInputRepository(self._session)
        unheard = await inputs.take_returned(run.run_uuid)
        if not unheard:
            return text
        said = "\n".join(extract_text(row.content) for row in unheard)
        return f"{localize(text)}\n\n{localize(t('bot.unheard', said=said))}"

    async def _answer(self, run_uuid: UUID) -> str:
        said = await LedgerRepository(self._session).last_words([run_uuid])
        return said.get(run_uuid, "")

    def _close(self) -> float:
        c = self._c
        c.run_uuid, c.asking, c.live, c.told = None, None, None, []
        return 0.0

    def _button(self, words: str) -> Button | None:
        base = self._o._settings.web_base_url.rstrip("/")
        return Button(words, f"{base}/chat/{self._c.thread_uuid}") if base else None

    async def _tell(
        self, run_uuid: UUID, key: str, title: str, text: str, button: Button | None = None
    ) -> None:
        c = self._c
        if key in c.told:
            return
        await self._say(run_uuid, key, title, text, button)
        c.told = [*c.told, key]

    async def _tell_unread(self, m: BotInbox) -> None:
        what = [_UNREAD.get(kind, kind) for kind in m.skipped]
        await self._reply(m, "skipped", t("bot.textOnly", what=what))

    async def _reply(self, m: BotInbox, what: str, text: str) -> None:
        with speaking(await self._language_of(m.uid)):
            await self._client.send(
                self._c.chat_uuid, f"in:{m.inbox_uuid}:{what}", title=t("bot.notice"), text=text
            )

    async def _inbox(self) -> list[BotInbox]:
        return list(
            await self._session.scalars(
                select(BotInbox)
                .where(BotInbox.chat_uuid == self._c.chat_uuid, BotInbox.handled_at.is_(None))
                .order_by(BotInbox.id)
                .limit(100)
            )
        )

    def _mark(self, rows: Sequence[BotInbox]) -> None:
        now = utcnow()
        for m in rows:
            m.handled_at, m.text = now, ""

    async def _done(self, rows: Sequence[BotInbox]) -> float:
        self._mark(rows)
        await self._session.commit()
        return 0.0

    async def roll_back(self, rows: Sequence[BotInbox | Run] = ()) -> None:
        await self._session.rollback()
        # 逐个：连着说的几句，通常一两行
        for row in (self._c, *rows):
            await self._session.refresh(row)

    async def give_up(self) -> None:
        c = self._c
        rows = [
            m for m in await self._inbox() if c.batch_uuid is None or m.batch_uuid == c.batch_uuid
        ]
        c.batch_uuid = None
        if rows:
            await self._reply(rows[0], "gave-up", t("bot.gaveUp"))
            self._mark(rows)

    async def abandon(self) -> None:
        c = self._c
        self._mark(await self._inbox())
        c.run_uuid = c.batch_uuid = c.asking = c.live = None
