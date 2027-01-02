from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

from atlas_engine.contracts import (
    ApprovalMode,
    ExecuteResponse,
    SandboxUnavailable,
    ToolEffect,
)
from atlas_engine.contracts.calls import CallRecord, Outcome
from atlas_engine.contracts.events import EventType, TraceEvent
from atlas_engine.contracts.filesystem import (
    NO_FILE,
    DeleteResult,
    LoadResult,
    ReadResult,
    SearchResult,
    WriteResult,
    create_file_data,
    slice_read_response,
    version_of,
)
from atlas_engine.contracts.journal import Change, Committed, MemoryJournal
from atlas_engine.contracts.ledger import Entry, EntryKind
from atlas_engine.contracts.model import (
    CallPiece,
    ModelRequest,
    ModelTraits,
    Piece,
    Reply,
    StopReason,
    TextPiece,
    ThinkingPiece,
    Usage,
    user_says,
)
from atlas_engine.contracts.spec import AgentSpec, ApprovalSpec, LimitSpec, ModelSpec
from atlas_engine.contracts.tools import OnBreak, ToolResult, ToolSpec, current_call
from atlas_engine.kernel.loop import End
from atlas_engine.kernel.runner import CallRunner
from atlas_engine.runtime import Capabilities, TurnBuilder, TurnDriver, TurnStart

RUN = UUID("00000000-0000-0000-0000-000000000001")
TRAITS = ModelTraits(
    "demo", "anthropic", context_window=200_000, max_output=64_000, inline_notes=True,
    inline_tools=True,
)  # fmt: skip


class Died(Exception):
    pass


@dataclass(frozen=True)
class Say:
    text: str = ""
    calls: tuple[tuple[str, str, Any], ...] = ()
    thinking: str = ""
    stop: StopReason | None = None
    usage: Usage = field(default_factory=lambda: Usage(1_000, 100))
    wait_s: float = 0

    def blocks(self) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        if self.thinking:
            blocks.append({"type": "thinking", "thinking": self.thinking, "signature": "sig"})
        if self.text:
            blocks.append({"type": "text", "text": self.text})
        for id_, name, args in self.calls:
            block: dict[str, Any] = {"type": "tool_use", "id": id_, "name": name, "input": args}
            if isinstance(args, str):
                block |= {"input": {}, "broken": args}
            blocks.append(block)
        return blocks


def call(id_: str, name: str, **args: Any) -> tuple[str, str, Any]:
    return id_, name, args


def asks(*calls: tuple[str, str, Any], text: str = "") -> Say:
    return Say(text, tuple(calls))


type Step = Say | BaseException | Callable[[ModelRequest], Say | BaseException]


class Script:
    def __init__(self, *steps: Step, traits: ModelTraits = TRAITS) -> None:
        self.traits = traits
        self.steps = list(steps)
        self.requests: list[ModelRequest] = []

    async def stream(self, request: ModelRequest) -> AsyncIterator[Piece | Reply]:
        self.requests.append(copy.deepcopy(request))
        step = self.steps.pop(0) if self.steps else Say("没有剧本了")
        said = step(request) if callable(step) else step
        if isinstance(said, BaseException):
            raise said
        if said.thinking:
            yield ThinkingPiece(0, said.thinking)
        for char in said.text:
            yield TextPiece(1, char)
            if said.wait_s:
                await asyncio.sleep(said.wait_s)
        for index, (id_, name, args) in enumerate(said.calls, 2):
            yield CallPiece(index, id_, name, json.dumps(args))
        stop = said.stop or (StopReason.TOOLS if said.calls else StopReason.END)
        yield Reply(said.blocks(), stop, said.usage, "demo", self.traits.protocol, spent=said.usage)

    async def ask(self, request: ModelRequest) -> Reply:
        async for piece in self.stream(request):
            if isinstance(piece, Reply):
                return piece
        raise AssertionError("没有给出回答")


class MemoryFiles:
    def __init__(self, files: Mapping[str, str] | None = None) -> None:
        self.files = {self.canonical(path): text for path, text in (files or {}).items()}
        self.writes: list[str] = []
        self.before_write: Callable[[str], None] = lambda _path: None

    def canonical(self, path: str) -> str:
        return "/" + path.strip("/")

    async def aread(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        text = self.files.get(self.canonical(path))
        if text is None:
            return ReadResult(error=f"File '{path}' not found")
        found = slice_read_response(create_file_data(text), offset, limit)
        found.version = version_of(text)
        return found

    async def aload(self, path: str) -> LoadResult:
        text = self.files.get(self.canonical(path))
        if text is None:
            return LoadResult()
        return LoadResult(text, version_of(text))

    async def asearch(
        self, prefix: str, *, pattern: str | None = None, max_keys: int = 1000
    ) -> SearchResult:
        return SearchResult(keys=[path for path in self.files if path.startswith("/" + prefix)])

    async def awrite(self, path: str, content: str, *, expect: str | None = None) -> WriteResult:
        key = self.canonical(path)
        self.before_write(key)
        now = version_of(self.files[key]) if key in self.files else NO_FILE
        if expect is not None and expect != now:
            return WriteResult(path=path, conflict=True)
        self.files[key] = content
        self.writes.append(key)
        return WriteResult(path=path, version=version_of(content))

    async def adelete(
        self, path: str, *, recursive: bool = False, expect: str | None = None
    ) -> DeleteResult:
        key = self.canonical(path)
        if key not in self.files:
            return DeleteResult(error=f"File '{path}' not found")
        if expect is not None and expect != version_of(self.files[key]):
            return DeleteResult(path=path, conflict=True)
        del self.files[key]
        return DeleteResult(path=path)


class FakeSandbox:
    id = "sandbox"

    def __init__(self, outputs: Mapping[str, str] | None = None) -> None:
        self.outputs = dict(outputs or {})
        self.ran: list[str] = []
        self.attached: list[Mapping[str, Any]] = []
        self.hang = asyncio.Event()
        self.hang.set()
        self.lost = False

    async def aexecute(
        self,
        command: str,
        *,
        timeout: int | None = None,
        cwd: str | None = None,
        begin: Any = None,
        stop: asyncio.Event | None = None,
    ) -> ExecuteResponse:
        if begin is not None:
            await begin({"sandbox": "s1", "cmd": command})
        self.ran.append(command)
        return await self._wait(command, stop)

    async def aattach(
        self, mark: Mapping[str, Any], *, stop: asyncio.Event | None = None
    ) -> ExecuteResponse:
        self.attached.append(mark)
        if self.lost:
            raise SandboxUnavailable("沙箱没了", kind="result_unknown")
        return await self._wait(str(mark["cmd"]), stop)

    async def _wait(self, command: str, stop: asyncio.Event | None) -> ExecuteResponse:
        finished = asyncio.create_task(self.hang.wait())
        stopped = asyncio.create_task((stop or asyncio.Event()).wait())
        try:
            await asyncio.wait({finished, stopped}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stopped.cancel()
            finished.cancel()
        if not self.hang.is_set():
            return ExecuteResponse("跑到一半", stopped=True)
        return ExecuteResponse(self.outputs.get(command, "ok"), 0)


class Gatekeeper:
    def __init__(self) -> None:
        self.status: dict[str, str] = {}
        self.asked: list[dict[str, Any]] = []
        self.withdrawn: list[str] = []
        self.broken = False

    async def check(self, *, approval_id: str, **about: Any) -> Any:
        if self.broken:
            return "failed"
        if approval_id not in self.status:
            self.status[approval_id] = "pending"
            self.asked.append({"approval_id": approval_id, **about})
        return self.status[approval_id]

    async def withdraw(self, approval_ids: Sequence[str]) -> None:
        self.withdrawn.extend(approval_ids)


class Spawner:
    def __init__(self) -> None:
        self.children: dict[str, tuple[str, str]] = {}

    async def spawn(self, name: str, task: str, *, call_id: str, **_about: Any) -> str:
        child = f"child-{call_id}"
        self.children[child] = (name, task)
        return child


@dataclass
class Outside:
    name: str = "mail__send"
    effect: ToolEffect = ToolEffect.EXTERNAL
    on_break: OnBreak = OnBreak.UNKNOWN
    server: str = "mail"
    timeout_s: float | None = 5
    answer: Any = "做好了"
    wait_s: float = 0
    done: list[dict[str, Any]] = field(default_factory=list)
    running: int = 0
    most: int = 0

    def spec(self) -> ToolSpec:
        schema = {"type": "object", "properties": {"n": {"type": "integer"}}}
        return ToolSpec(
            self.name, self.name, schema, self.run, self.effect, self.on_break, self.timeout_s,
            self.server,
        )  # fmt: skip

    async def run(self, **args: Any) -> ToolResult | str:
        assert current_call() is not None
        self.running += 1
        self.most = max(self.most, self.running)
        try:
            await asyncio.sleep(self.wait_s)
            answer = self.answer(args) if callable(self.answer) else self.answer
            if isinstance(answer, BaseException):
                raise answer
            self.done.append(args)
            return answer
        finally:
            self.running -= 1


def reader(name: str = "look", **about: Any) -> Outside:
    return Outside(**{"name": name, "effect": ToolEffect.READ, "on_break": OnBreak.RERUN, **about})


class Ledger(MemoryJournal):
    def __init__(self, entries: Sequence[Entry] = ()) -> None:
        super().__init__(entries)
        self.dies: Callable[[Change], str | None] = lambda _change: None

    async def commit(self, change: Change) -> Committed:
        when = self.dies(change)
        if when == "before":
            raise Died
        committed = await super().commit(change)
        if when == "after":
            raise Died
        return committed


class Cancel:
    def __init__(self) -> None:
        self.asked = False

    async def is_cancelled(self) -> bool:
        return self.asked


@dataclass
class Rig:
    model: Script
    tools: Sequence[Outside] = ()
    files: MemoryFiles | None = None
    sandbox: FakeSandbox | None = None
    gate: Gatekeeper = field(default_factory=Gatekeeper)
    spawner: Spawner = field(default_factory=Spawner)
    mode: ApprovalMode = "auto"
    spec: dict[str, Any] = field(default_factory=dict)
    caps: dict[str, Any] = field(default_factory=dict)
    says: str = "帮我做一件事"
    journal: Ledger = field(init=False)
    cancel: Cancel = field(default_factory=Cancel)
    waits: dict[str, Any] = field(default_factory=dict)
    decisions: dict[str, Any] = field(default_factory=dict)
    events: list[TraceEvent] = field(default_factory=list)
    on_event: Callable[[TraceEvent], None] = lambda _event: None
    end: End | None = None
    run_id: UUID = RUN

    def __post_init__(self) -> None:
        self.journal = Ledger()
        self.ask(self.says)

    def ask(self, text: str) -> None:
        self.journal._append([replace(user_says(text), run_id=str(self.run_id))])

    def agent(self) -> AgentSpec:
        names = ["write_todos", "ask_user_question"]
        names += ["filesystem"] if self.files is not None else []
        names += ["bash"] if self.sandbox is not None else []
        about: dict[str, Any] = {
            "tool_names": tuple(names),
            "approval": ApprovalSpec(default_mode=self.mode),
            "limits": LimitSpec(),
            **self.spec,
        }
        return AgentSpec("demo", "示例", "你是助手", ModelSpec("demo"), **about)

    def capabilities(self) -> Capabilities:
        about: dict[str, Any] = {
            "tools": [tool.spec() for tool in self.tools],
            "filesystem": self.files,
            "sandbox": self.sandbox,
            "approvals": self.gate,
            "spawner": self.spawner,
            **self.caps,
        }
        return Capabilities(self.model, **about)

    def start(self) -> TurnStart:
        return TurnStart(
            str(self.run_id),
            list(self.journal.entries),
            calls=list(self.journal.calls.values()),
            waits=self.waits,
            decisions=self.decisions,
            state=dict(self.journal.state),
            opening=self.journal.opening,
            version="v1",
        )

    async def run(self) -> Rig:
        builder = TurnBuilder(runner=CallRunner(retry_after_s=0))
        loop = builder.build(self.agent(), self.capabilities(), self.start(), self.journal)
        driver = TurnDriver(self.run_id, cancel_poll_s=0.01)
        segment = _Segment(self.agent())
        self.events = [driver.begin(segment)]
        self.end = None
        async for event in driver.run(loop, cancel=self.cancel):
            self.events.append(event)
            self.on_event(event)
        self.end = driver.ending.end if driver.ending else None
        self.waits = dict(driver.ending.waits) if driver.ending else {}
        return self

    async def dies(self, when: Callable[[Change], str | None]) -> Rig:
        self.journal.dies = when
        try:
            await self.run()
        except Died:
            pass
        else:
            raise AssertionError("剧本里应该在这里断掉")
        self.journal.dies = lambda _change: None
        return self

    def decide(self, call_id: str, **outcome: Any) -> None:
        token = self.waits[call_id]["token"]
        self.decisions[token] = outcome
        self.gate.status[token] = outcome.get("status", "")

    def of(self, kind: EventType) -> list[dict[str, Any]]:
        return [event.data for event in self.events if event.type is kind]

    @property
    def last(self) -> TraceEvent:
        return self.events[-1]

    def results(self) -> dict[str, tuple[Outcome, str]]:
        return {
            block["tool_use_id"]: (Outcome(block["outcome"]), _text(block["content"]))
            for entry in self.journal.entries
            if entry.kind is EntryKind.RESULTS
            for block in entry.content
        }

    def outcomes(self) -> dict[str, str]:
        return {call_id: outcome.value for call_id, (outcome, _) in self.results().items()}

    def kinds(self) -> list[str]:
        return [entry.kind.value for entry in self.journal.entries]

    def open_calls(self) -> list[CallRecord]:
        return list(self.journal.calls.values())


@dataclass(frozen=True)
class _Segment:
    spec: AgentSpec
    start_seq: int = 0
    base_depth: int = 0
    approval_mode: str | None = None
    undecided: tuple[str, ...] = ()


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "".join(str(block.get("text") or "") for block in content)
