"""执行循环：驱动装好的图，产出 TraceEvent 流（文档 §4.5）。

★ 与 assemble.py 是一对：assemble 管「图长什么样」，这里管「怎么跑完一轮」。
  刻意保持无基础设施（不碰 DB / Redis / Settings）—— 守卫见
  test_engine_purity.py 的 server 纯层测试。

P4 起内部改为驱动 kernel 的 agent 图（工具调用、待办、虚拟文件系统），
**对外签名与 TraceEvent 契约不变** —— 这正是 §4.2 那层隔离的意义：
内核换了，web 一行不用动。

设计要点：
  · **模型由调用方注入**，engine 不读配置、不碰凭据；单测塞假模型即可
    脱离 DB 与网络运行（§16 P1 的完成标准，P4 之后仍然成立）。
  · 时钟可注入，事件时间戳因此确定。
  · 永不向调用方抛异常 —— 失败也是事件（run.failed），server 的 SSE
    中继只需一条路径。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Collection,
    Iterator,
    Mapping,
    Sequence,
)
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)

from atlas_engine.contracts import (
    REFUSAL_STOP_REASONS,
    EngineError,
    ModelEmptyResponse,
    ModelOutputTruncated,
    ModelRefused,
    WaitingOn,
    classify,
)
from atlas_engine.contracts.events import Answer, EventFactory, EventType, Thinking, TraceEvent
from atlas_engine.contracts.mcp_naming import mcp_calls
from atlas_engine.contracts.messages import StoredLike
from atlas_engine.contracts.spec import AgentSpec
from atlas_engine.kernel.context.recovery import is_output_truncated
from atlas_engine.kernel.middleware.subagents import SUBAGENT_TOOL, task_brief
from atlas_engine.runtime.failures import GatewayFailureExplainer
from atlas_engine.runtime.messages import Transcript, history_messages
from atlas_engine.runtime.skill_events import SkillLoadTracker
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY
from atlas_engine.runtime.translator import (
    extract_text,
    extract_thinking,
    has_thinking,
    normalize_usage,
    thinking_signal,
    tool_calls_from,
    tool_result_from,
)

logger = logging.getLogger(__name__)


class CancelToken(Protocol):
    """取消信号。server 注入 Redis 实现（run:cancel:{run_id}），测试注入假的。"""

    async def is_cancelled(self) -> bool: ...


#: 标题生成器：拿本轮回答文本，返回 thread.title_generated 的 data（§8）
Titler = Callable[[str], Awaitable["dict[str, Any] | None"]]


class SegmentInput(Protocol):
    """runner 从一段里读的东西（server 的 executor/segment_data.py::Segment 满足它）。

    ★ runner 是纯计算层，不认识 Segment 本身：那上面带着会话的 ORM 行和模型端点。
    ★ 历史交的是**存储格式**（contracts.messages）和压缩摘要：转成框架的消息是原生运行时
      自己的事，server 和 CLI 运行时都不认识 LangChain 的消息类型。
    """

    @property
    def spec(self) -> AgentSpec: ...
    @property
    def input_content(self) -> Any: ...
    @property
    def history(self) -> Sequence[StoredLike]: ...
    @property
    def summary(self) -> str | None: ...
    @property
    def start_seq(self) -> int: ...
    @property
    def resume(self) -> bool: ...
    @property
    def base_depth(self) -> int: ...
    @property
    def waiting_on(self) -> Mapping[str, Any]: ...
    @property
    def decisions(self) -> Mapping[str, Any]: ...
    @property
    def approval_mode(self) -> str | None: ...
    @property
    def run_state(self) -> Mapping[str, Any]: ...


class _NeverCancelled:
    async def is_cancelled(self) -> bool:
        return False


class _CancelWatch:
    """等图的下一帧时盯着取消位：每 every_s 秒查一次，看到置位就取消正在执行的图。

    ★ 为什么要盯：工具跑着的时候图没有新帧，只在两帧之间查的话，一条长命令要跑完才停得下来。
      取消正在执行的图，正在跑的工具随之收到取消（沙箱命令由它自己按取消位中断）。
    ★ 只在「正在等下一帧」时取消本任务：调用方处理事件（落库、推流）时不打断它，那时由两帧之间的
      检查接住。等帧时本任务一定挂在图里，取消只会落进图的 await 链。
    """

    def __init__(self, cancel: CancelToken, every_s: float) -> None:
        self._cancel = cancel
        self._every_s = every_s
        #: 驱动这一轮的任务（每次等帧时取：调用方换任务驱动生成器也不会打错）
        self._task: asyncio.Task[Any] | None = None
        self._watcher: asyncio.Task[None] | None = None
        #: 正在等图的下一帧
        self.waiting = False
        self.fired = False

    def start(self) -> None:
        self._watcher = asyncio.create_task(self._watch(), name="run-cancel-watch")

    def stop(self) -> None:
        if self._watcher is not None:
            self._watcher.cancel()

    async def _watch(self) -> None:
        while not self.fired:
            await asyncio.sleep(self._every_s)
            # 查完再看一次 waiting：查的这一会儿图可能已经交出了下一帧
            if self.waiting and await self._cancel.is_cancelled() and self.waiting:
                self.fired = True
                if self._task is not None:
                    self._task.cancel()

    def claim(self) -> bool:
        """本任务收到的取消是不是自己发的。是就收回（uncancel）；同时还有别人取消（交接、租约
        丢失）就不算 —— 交给调用方，接手的实例会看到取消位。"""
        if not self.fired or self._task is None:
            return False
        return self._task.uncancel() == 0

    async def frames(self, stream: AsyncIterator[Any]) -> AsyncIterator[Any]:
        it = aiter(stream)
        while True:
            self._task, self.waiting = asyncio.current_task(), True
            try:
                frame = await anext(it)
            except StopAsyncIteration:
                return
            finally:
                self.waiting = False
            yield frame


def _utcnow() -> datetime:
    return datetime.now(UTC)


#: 两帧之间最多隔多久查一次取消位（秒）。用户点停止后最多多吐这么久的字
_FRAME_CANCEL_CHECK_S = 0.25


def _graph_input(
    history: Sequence[BaseMessage],
    input_content: str | list[dict],
    *,
    resume: bool = False,
    waiting_on: Mapping[str, Any] | None = None,
    decisions: Mapping[str, Any] | None = None,
    approval_mode: str | None = None,
    run_id: UUID | None = None,
    run_state: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """system_prompt 交给 agent 自己拼，这里**不再重复塞 SystemMessage**。

    ★ resume=True 时不 append 输入：那一段是续跑，用户的提问早已在 history
      里（连同上一段的工具调用与结果）。再 append 一遍的表现是模型把同一个
      问题回答两次，而第二次还带着第一次的上下文 —— 看起来像它自言自语。

    ★ 续跑时 waiting_on 必须和消息一起交回（contracts/suspension.py）。只交消息
      的话，悬空的 tool_call 看不出是「在等」还是「被放弃」—— 图入口的 Patch
      会给它补一句 cancelled，模型照着回答，被批准的工具永远不执行。
    """
    messages = list(history)
    if not resume:
        messages.append(HumanMessage(content=input_content))  # type: ignore[arg-type]
    # ★ 上一段落库的 state（run_state 表）放在最前：下面的键由本段显式给出，不能被它盖掉。
    #   图的输入 schema 里没有的键（比如这个 agent 没勾 write_todos 时的 todos）被静默忽略
    graph_input: dict[str, Any] = {**(run_state or {}), "messages": messages}
    # 审批 / 提问的 id 由 (run_id, tool_call_id) 派生（kernel approval.run_id_of）
    if run_id is not None:
        graph_input["run_id"] = str(run_id)
    # 本段开始时的审批模式（run.approval_mode）。不传则由 PermissionMiddleware 取智能体默认
    if approval_mode:
        graph_input["approval_mode"] = approval_mode
    if waiting_on:
        graph_input["waiting_on"] = dict(waiting_on)
        graph_input["decisions"] = dict(decisions or {})
    return graph_input


#: 标题生成的兜底上限。真正的 3s 预算在调用方的 titler 内部（文档 §8.2），
#: 这里只是防止一个挂住的 titler 把 run.finished 永远拖着不发。
_TITLE_GUARD_S = 8.0

#: 图内部经 custom stream 通道送出的事件 —— 中间件够不到 runner 的事件工厂
_CUSTOM_EVENTS = {
    "approval.required": EventType.APPROVAL_REQUIRED,
    "context.compacted": EventType.CONTEXT_COMPACTED,
    "context.cleared": EventType.CONTEXT_CLEARED,
    "context.usage": EventType.CONTEXT_USAGE,
    # 文件不走 graph state 时的补发通道（工作区的写路径经此）
    "file.written": EventType.FILE_WRITTEN,
    # 审批模式变了（规划模式下计划获批）：执行器据此把新模式随检查点落库
    "agent.mode": EventType.AGENT_MODE,
    # 用户回答了 ask_user_question：卡片据此显示答案（进轨迹，刷新后也在）
    "question.answered": EventType.QUESTION_ANSWERED,
    # 请人接管浏览器有了结果：接管卡片据此显示「已交还 / 没有处理」
    "takeover.settled": EventType.TAKEOVER_SETTLED,
}


def _started_data(spec: AgentSpec, approval_mode: str | None = None) -> dict[str, Any]:
    started: dict[str, Any] = {
        "agent_slug": spec.slug,
        "agent_name": spec.name,
        "model": spec.model.model,
        # 界面看 thinking == "off" 决定等待时说什么；没配置的由网关按登记补，这里记 auto
        "params": dict(spec.model.params),
        "effort": spec.model.params.get("effort"),
        "thinking": spec.model.params.get("thinking") or "auto",
        "tools": sorted(spec.tool_names),
        # 审计与前端展示：这一段开始时的审批模式
        "approval_mode": approval_mode or spec.approval.default_mode,
    }
    # 请求了但本期未接的工具要报出来，不能静默忽略（§13.2）
    if missing := TOOL_REGISTRY.unsupported(spec):
        started["unsupported_tools"] = missing
    return started


class TurnDriver:
    """驱动一张装好的图跑一段，把节点更新翻成 TraceEvent 流。

    ★ 永不向调用方抛异常，失败也是事件；每步查一次取消。
    """

    def __init__(
        self,
        run_id: UUID,
        *,
        clock: Callable[[], datetime] | None = None,
        cancel_poll_s: float = 1.0,
    ) -> None:
        """cancel_poll_s：等下一帧时多久查一次取消位（工具跑着时没有新帧，见 _CancelWatch）。"""
        self._run_id = run_id
        self._clock = clock or _utcnow
        self._cancel_poll_s = cancel_poll_s

    def _events(self, segment: SegmentInput) -> EventFactory:
        return EventFactory(
            self._run_id,
            self._clock,
            start_seq=segment.start_seq,
            base_depth=segment.base_depth,
        )

    def failed_before_start(
        self,
        segment: SegmentInput,
        *,
        kind: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> list[TraceEvent]:
        """图还没装出来就失败了（装配期）—— 照样产出 run.started → run.failed。

        ★ 此前装配异常直接冒泡到执行器兜底：run 落成「执行器内部错误」，
          **一个事件都不发**。SSE 上既无开始也无结束，前端只能干等；而
          「MCP server 上不存在工具 X」这种能直接指出病根的信息只留在服务端日志里。

        ★ 用与 run() 同样的 EventFactory 规则编号（segment.start_seq 接着数），所以 seq
          契约不破；run.started 的 data 与正常路径同形，前端不用区分这是哪条路。
        """
        events = self._events(segment)
        return [
            events.make(EventType.RUN_STARTED, _started_data(segment.spec)),
            events.make(
                EventType.RUN_FAILED,
                {"error_kind": kind, "message": message, "retryable": False, **(details or {})},
            ),
        ]

    async def run(
        self,
        graph: Any,
        segment: SegmentInput,
        *,
        cancel: CancelToken | None = None,
        titler: Titler | None = None,
        transcript: Transcript | None = None,
        notices: Sequence[tuple[EventType, dict[str, Any]]] = (),
    ) -> AsyncIterator[TraceEvent]:
        """驱动一张**已装配好的图**跑一段，产出 TraceEvent 流。

        ★ 图由调用方装配（runtime/assemble.py 的 GraphBuilder）—— runner 只管
          执行循环与事件推导。这一段要跑什么都在 segment 里（SegmentInput：
          输入、历史、续跑、序号起点、委派深度、挂起现场、审批模式、
          跨段 state），这里只剩 runner 自己消费的注入点：

        cancel / titler  取消信号、标题生成器（时钟、多久查一次取消位在构造时给）

        transcript: 收集本轮**实际产生**的消息（模型的 tool_use、工具的结果）。
            调用方要落库这些消息时传进来；不传就不收集，零开销。见
            runtime/messages.py::Transcript。

        notices: 装配期发现、要让用户看见的情况（技能被下架跳过、MCP 工具定义变了）。
            紧跟 run.started 产出 —— 装配发生在事件工厂之前，由这里统一编号才能
            保住 seq 无空洞（契约规则 2）。

        spec 在这里只读 run.started 的元信息 —— 调用方必须保证 graph 与 spec 出自同一份配置
        （assemble.py 是唯一装配点）。步数、token 上限都在图里（kernel/middleware/limits.py）。

        ★ segment 里几个字段在这里的语义：
          start_seq     事件序号的起点。同一个 run 分多段执行时，第二段必须接着第一段往下数
                        —— 前端靠 seq 去重与补齐（契约规则 2）
          resume        本次是续跑，输入已在 history 里，不要再 append
          base_depth    委派树里的深度（主 run 0，子 run 1），叠加到所有事件的 depth 上
          waiting_on / decisions  续跑时交回图的挂起现场（contracts/suspension.py）
          approval_mode 本段开始时的审批模式；计划获批时图内会改它，经 agent.mode 事件落库
          run_state     上一段落库的图 state（如 todos），原样作为图的输入交回
        """
        spec = segment.spec
        input_content = segment.input_content
        history = history_messages(segment.history, summary=segment.summary)
        resume, run_id = segment.resume, self._run_id
        waiting_on, decisions = segment.waiting_on, segment.decisions
        approval_mode, run_state = segment.approval_mode, segment.run_state
        spec.validate()

        cancel = cancel or _NeverCancelled()
        transcript = transcript if transcript is not None else Transcript()
        tick = self._clock
        events = self._events(segment)

        yield events.make(EventType.RUN_STARTED, _started_data(spec, approval_mode))
        for kind, data in notices:
            yield events.make(kind, data)

        answer = Answer()
        # 思考按次分块（每次模型调用一块）；call 记这次模型调用从什么时候开始、是哪一次 ——
        # 没有思考正文（加密 / 省略）时用时从调用开始算
        thinking = Thinking()
        call: _ModelCall = _ModelCall(started=tick())

        def sealed() -> list[TraceEvent]:
            """还没封口的思考封口（正文、工具、收尾之前都要先封：前端据此停表）。"""
            return [events.make(kind, data) for kind, data in thinking.seal(tick())]

        usage: dict[str, int] = {}
        thinking_seen = False
        refused = False
        # 历史里已有真实结果的 tool_call。续跑时 kernel 会把并行批里已完成的兄弟调用原样返回
        # （不重跑，见 SuspensionMiddleware.wrap_tool_call），它们会再出现在 updates 里 ——
        # 不能再发一次 tool.completed，更不能再落一行库（否则下次续跑同一调用有两份结果）。
        # ★ 这一段里新拿到真实结果的调用也加进来（见下面 updates 分支）：同一个调用的结果
        #   若在后续帧里再出现一次，就是重复，不再发事件、不再落库
        settled = {m.tool_call_id for m in history if isinstance(m, ToolMessage)}
        # 历史里已经发起过的调用（含参数解析失败的）：它们的 started 在之前的 run / 段里报过。
        # 中间件整段写回历史时（补丁给悬空调用补结果、压缩）它们会原样再出现在 updates 里，
        # 不能再报一遍 —— 112 上会话 e3ced303 的第 2 个 run 就因此多出两个委派框。
        # ★ 本段每报一条 started 也记进来（_from_updates 就地更新）：压缩在 run 中途
        #   改写历史时，本段早先的调用同样会再出现
        announced = {
            str(call["id"])
            for m in history
            if isinstance(m, AIMessage)
            for call in (*m.tool_calls, *m.invalid_tool_calls)
            if call.get("id")
        }
        # 被放弃的调用：历史里发起了、没有结果、本段也不在等（不在 waiting_on 里）。
        # SuspensionMiddleware 在图入口给它们补的「已取消」是给模型看的占位，不是本段的工具结果
        abandoned = announced - settled - set(waiting_on or {})
        # MCP 工具的模型侧名 → (server, 线上名)：tool.started 据此标来源
        mcp = mcp_calls(spec.tool_names)
        # 「模型读了某个技能的 SKILL.md」→ skill.loaded（技能 / MCP 设计 §7.4）
        skills = SkillLoadTracker(spec.skills)
        # 图最终的 waiting_on —— 非空说明图是因为挂起才跳出的（取自 values 流的最后一帧）
        waits: WaitingOn = {}
        watch = _CancelWatch(cancel, self._cancel_poll_s)
        watch.start()

        try:
            # ★ 一轮没有时间上限：在干活就不中断。单次模型调用（model_timeout_s）与
            #   单次工具调用（如 mcp_call_timeout_s）各有超时，不会无限挂住；
            #   结束只由完成、出错、用户取消、步数与 token 上限（图里的 RunBudgetMiddleware）决定。
            # ★ subgraphs=True：子智能体的内部步骤会以带命名空间的形式流出来。
            #   命名空间深度就是 agent 深度 —— 主 agent 是 ()，子智能体是
            #   ('tools:<id>',)。这是 TraceEvent.depth 的唯一来源。
            stream = graph.astream(
                _graph_input(
                    history,
                    input_content,
                    resume=resume,
                    waiting_on=waiting_on,
                    decisions=decisions,
                    approval_mode=approval_mode,
                    run_id=run_id,
                    run_state=run_state,
                ),
                # custom 是审批中间件把「需要确认」送出来的通道 ——
                # 它在图内部执行，够不到 runner 的事件工厂（§12.2）。
                # values 只为取最终的 waiting_on：挂起时它要与消息一起落库。
                stream_mode=["updates", "messages", "custom", "values"],
                subgraphs=True,
            )
            loop = asyncio.get_running_loop()
            next_check = 0.0
            async for ns, mode, chunk in watch.frames(stream):
                # ★ 两帧之间查取消位，按时间节流：流式输出时一个 token 就是一帧，逐帧查等于每个
                #   token 多一次 Redis 往返。等帧期间（工具在跑、模型在想）由 _CancelWatch 每
                #   cancel_poll_s 盯着；看门狗已经发过取消的（被图吞掉了）不用再问 Redis
                now = loop.time()
                if watch.fired or now >= next_check:
                    next_check = now + _FRAME_CANCEL_CHECK_S
                    cancelled = watch.fired or await cancel.is_cancelled()
                else:
                    cancelled = False
                if cancelled:
                    watch.claim()  # 盯取消位的那边发过取消、被图吞掉了：收回，别留给后面的 await
                    for event in sealed():
                        yield event
                    if usage:  # 取消前已经花掉的也要入账（见下面失败分支的说明）
                        yield events.make(EventType.USAGE_UPDATED, dict(usage))
                    yield events.make(
                        EventType.RUN_CANCELLED,
                        {"partial_text_len": len(answer.text)},
                    )
                    return

                # ★ **局部**深度：图内子图的命名空间层数，与这个 run 在委派树
                #   里的位置无关。后者是 base_depth，由 EventFactory 叠加。
                #
                #   两者必须分开：委派模式下图内不编译子图，所以 local_depth
                #   恒为 0 —— 而子 run 的事件要带 depth=1。混用的话下面那些
                #   `local_depth == 0` 的判据会把子 run 的正文全部丢掉，症状是
                #   「子智能体状态 succeeded、模型确实被调用、内容凭空消失」。
                local_depth = len(ns)

                if mode == "messages":
                    msg = chunk[0] if isinstance(chunk, tuple) else chunk
                    if local_depth == 0 and isinstance(msg, AIMessageChunk):
                        call.observe(msg.id, tick)
                    for event in _from_messages(
                        chunk, events, answer, local_depth, thinking=thinking, now=tick(), call=call
                    ):
                        yield event
                    if isinstance(msg, AIMessageChunk):
                        # §13.1 model_refused：不是故障，重试无用，
                        # 把模型自己的说明原样展示给用户
                        meta = getattr(msg, "response_metadata", None) or {}
                        if meta.get("stop_reason") in REFUSAL_STOP_REASONS:
                            refused = True
                        thinking_seen = thinking_seen or has_thinking(msg.content)
                        # ★ 累加而非覆盖：一轮对话里模型被调用多次（每次工具
                        #   往返一次），子智能体还会再调。覆盖的话只剩最后一次，
                        #   token 上限形同虚设，账面也对不上。
                        _accumulate(usage, normalize_usage(msg.usage_metadata))
                elif mode == "updates":
                    fresh: list[BaseMessage] = []
                    if local_depth == 0:
                        # 节点有了结果 = 这次模型调用结束了（工具调用、工具结果之前先给思考封口）；
                        # 下一次模型调用从这之后开始
                        for event in sealed():
                            yield event
                        call.restart(tick())
                        fresh = [
                            m
                            for m in _transcript_messages(chunk)
                            if not (isinstance(m, ToolMessage) and m.tool_call_id in settled)
                        ]
                        transcript.extend(fresh)
                    for event in _from_updates(
                        chunk,
                        events,
                        local_depth,
                        answer,
                        settled,
                        announced=announced,
                        abandoned=abandoned,
                        mcp=mcp,
                    ):
                        yield event
                        for kind, data in skills.observe(event.type, event.data):
                            yield events.make(kind, data, local_depth)
                    # 防线：ToolNode 可能把同一批结果交出不止一次（续跑跳 tools 时，已完成的
                    # 调用原样返回）。记一份就够，后面再出现的同一调用一律当重复跳过
                    settled.update(m.tool_call_id for m in fresh if isinstance(m, ToolMessage))
                elif mode == "values" and local_depth == 0 and isinstance(chunk, dict):
                    waits = dict(chunk.get("waiting_on") or {})
                elif mode == "custom" and isinstance(chunk, dict):
                    kind = chunk.get("kind")
                    if kind == "usage.delta":
                        # ★ 复合工具内部的模型调用不经过主图，不自报的话
                        #   usage 与 max_total_tokens 对它们全盲
                        #   （docs/research-loop.md §3）。不是事件，只入账。
                        _accumulate(
                            usage,
                            {k: v for k, v in chunk.items() if isinstance(v, int)},
                        )
                    elif kind in _CUSTOM_EVENTS:
                        payload = {k: v for k, v in chunk.items() if k != "kind"}
                        yield events.make(_CUSTOM_EVENTS[kind], payload, local_depth)

        except asyncio.CancelledError:
            if not watch.claim():  # 不是取消位触发的（交接、租约丢失、停机）：照常往上抛
                raise
            for event in sealed():
                yield event
            if usage:
                yield events.make(EventType.USAGE_UPDATED, dict(usage))
            yield events.make(EventType.RUN_CANCELLED, {"partial_text_len": len(answer.text)})
            return
        except EngineError as exc:
            # ★ 失败前已经花掉的 token 也要入账：inprocess 只从 usage.updated 取用量，
            #   不发的话失败 run 记成 0 —— 成本、max_total_tokens 的跨段累计都会偏低
            #   （2026-10-13 评测 atlas-eng/long-read：上下文溢出失败的 run total_tokens=0）
            for event in sealed():
                yield event
            if usage:
                yield events.make(EventType.USAGE_UPDATED, dict(usage))
            yield events.make(
                EventType.RUN_FAILED,
                {
                    "error_kind": exc.kind,
                    "message": exc.message,
                    "retryable": exc.retryable,
                    **exc.details,
                },
            )
            return
        except Exception as exc:  # 上游 / 网关异常
            # §13.1：按状态码分类，而不是一律归成 model_unavailable ——
            # 用户看到限流会以为服务挂了，两者的处置完全不同。
            # 模型网关的拒绝先按它给的原因说清楚：找人授权，还是稍后重发（模型管理方案 §7.3）
            classified = GatewayFailureExplainer.explain(exc) or classify(exc)
            # ★ 给用户的说法是归好类的（不带原文）；原文只进日志，排查时按 run_id 找
            logger.warning(
                "run %s 模型调用失败（%s，%s）：%s",
                run_id,
                spec.model.model,
                classified.kind,
                str(exc)[:2000],
            )
            for event in sealed():
                yield event
            if usage:
                yield events.make(EventType.USAGE_UPDATED, dict(usage))
            yield events.make(
                EventType.RUN_FAILED,
                {
                    "error_kind": classified.kind,
                    "message": classified.message,
                    "retryable": classified.retryable,
                    **classified.details,
                },
            )
            return
        finally:
            watch.stop()

        for event in sealed():
            yield event
        if usage:
            usage["thinking_occurred"] = thinking_seen  # type: ignore[assignment]
            yield events.make(EventType.USAGE_UPDATED, dict(usage))

        yield events.make(EventType.MESSAGE_COMPLETED, {"content": answer.content()})

        # ★ 图跳出是因为还有东西在等 → 这一段到此为止，run 没结束。
        #
        # ★ 事件里是数组（前端的 SuspensionWait[]），落库时 server 按 tool_call_id 还原成
        #   state 的形状（inprocess._persist）。
        if waits:
            yield events.make(
                EventType.RUN_SUSPENDED,
                {
                    "waiting_on": [{"tool_call_id": cid, **wait} for cid, wait in waits.items()],
                    "partial_text_len": len(answer.text),
                },
            )
            return

        # 下面几处要的是**全文**，不是分段：拒答说明、标题素材、字数统计，
        # 三者都与「模型说了几轮」无关。
        text = answer.text

        if failed := self._verdict(spec, transcript, text, refused=refused):
            yield events.make(EventType.RUN_FAILED, failed)
            return

        # ★ 这里不再查 token 上限：图里每次调模型之前查（RunBudgetMiddleware）。走到这里说明模型已经
        #   答完了，返回后再判只会把做完的一轮改判失败（会话 01a1f830）。
        total = usage.get("total_tokens", 0)

        # §8.1：标题并入 run 的收尾阶段。SSE 在 run.finished 后就关闭了，
        # 异步生成的标题送不出去，所以必须在这之前发完。
        if titler is not None and (title_data := await _generate_title(titler, text)):
            yield events.make(EventType.TITLE_GENERATED, title_data)

        yield events.make(EventType.RUN_FINISHED, {"total_tokens": total, "text_len": len(text)})

    def _verdict(
        self, spec: AgentSpec, transcript: Transcript, text: str, *, refused: bool
    ) -> dict[str, Any] | None:
        """图正常跑完了，但这一段算不算成功：拒答、没写完、什么都没产出都是失败。None = 成功。"""
        if refused:
            return {
                "error_kind": ModelRefused.kind,
                "message": text or "模型拒绝作答",
                "retryable": False,
            }

        # 最后一次回复被输出上限截断、没调工具：没写完（上下文中间件已经调高上限重试过一次）
        last = next((m for m in reversed(transcript.messages) if isinstance(m, AIMessage)), None)
        if last is not None and is_output_truncated(last) and not last.tool_calls:
            logger.warning(
                "run %s 模型（%s）的回复写到输出上限被截断", self._run_id, spec.model.model
            )
            return {
                "error_kind": ModelOutputTruncated.kind,
                "message": "回复超过了模型一次能写的长度，没写完。可以让它分几步做"
                "（大段内容分几个文件写），或者换一个输出上限更大的模型",
                "retryable": ModelOutputTruncated.retryable,
            }

        # 这一段什么也没产出（没有正文、没调工具、没拿到工具结果）：模型异常结束，不能记成成功
        if not text and not _acted(transcript):
            logger.warning("run %s 模型（%s）这一轮没有任何输出", self._run_id, spec.model.model)
            return {
                "error_kind": ModelEmptyResponse.kind,
                "message": "模型这次没有给出回复，请重试，或者换一个模型",
                "retryable": ModelEmptyResponse.retryable,
            }
        return None


def _acted(transcript: Transcript) -> bool:
    """这一段有没有动作：模型发起过工具调用（含参数写坏的），或拿到过工具结果（续跑段）。"""
    return any(
        isinstance(m, ToolMessage)
        or (isinstance(m, AIMessage) and bool(m.tool_calls or m.invalid_tool_calls))
        for m in transcript.messages
    )


async def _generate_title(titler: Titler, text: str) -> dict[str, Any] | None:
    """调用注入的标题生成器。失败一律吞掉 —— 没有标题不该让整个 run 失败。"""
    try:
        async with asyncio.timeout(_TITLE_GUARD_S):
            return await titler(text)
    except Exception:
        # TimeoutError 也在此列（它是 OSError 的子类）。
        # CancelledError 是 BaseException，不会被吞 —— 取消必须继续传播。
        return None


#: transcript 只收这两个节点的输出。
#:
#: ★ 中间件节点（`<name>.before_model` 等）一概不收。压缩中间件会改写 state
#:   里的 messages —— 驱逐旧消息、换成一段摘要。那是**模型视角**的变化；落库
#:   的必须是原始全量（「压缩只改变模型视角，原始消息一条不丢」）。收了的话
#:   一次压缩会让 transcript 里凭空多出一条摘要消息，而原文那几条还在，
#:   下一段执行时模型会看到同一段内容的两个版本。
_TRANSCRIPT_NODES = frozenset({"model", "tools"})


def _node_updates(chunk: Any) -> Iterator[tuple[str, dict[str, Any]]]:
    """updates 的一帧 → (节点名, 该节点的一份更新)。

    ★ 一个节点的更新可能是**列表**：续跑跳 tools 时 ToolNode 一次跑整批调用，只要
      其中有中间件返回 Command（审批放行、委派填结论都会），整批更新就以列表交出
      （每个调用一份）。只认 dict 的话，这一段执行出来的工具结果既不发事件、也不落库。
    """
    if not isinstance(chunk, dict):
        return
    for node, payload in chunk.items():
        for update in payload if isinstance(payload, list) else [payload]:
            if isinstance(update, dict):
                yield node, update


def _transcript_messages(chunk: Any) -> list[BaseMessage]:
    """updates 的一帧 → 该帧里新产生的消息（按节点过滤）。"""
    out: list[BaseMessage] = []
    for node, payload in _node_updates(chunk):
        if node not in _TRANSCRIPT_NODES:
            continue
        for message in payload.get("messages") or []:
            if isinstance(message, BaseMessage):
                out.append(message)
    return out


def _accumulate(total: dict[str, int], delta: dict[str, int]) -> None:
    """逐键累加 usage。thinking_occurred 之类的非计数字段由调用方另行处理。"""
    for key, value in delta.items():
        if isinstance(value, int):
            total[key] = total.get(key, 0) + value


class _ModelCall:
    """这一段里当前这次模型调用：从什么时候开始、是哪一次（chunk 的 id）、开没开口。

    只用来给没有思考正文的思考（加密 / 省略，只有签名）算用时 —— 从调用开始到签名到达。

    ★ spoke：这次调用已经出了正文或工具调用。一次调用里思考块都排在正文、工具调用前面，
      开口之后再来的思考信号只能是前面那块迟到的签名（llama.cpp 等兼容上游把思考块的
      signature_delta 拖到整条消息末尾才发），不能当成新的一块「没有正文的思考」。
    """

    def __init__(self, *, started: datetime) -> None:
        self.started = started
        self.spoke = False
        self._id: str | None = None

    def observe(self, msg_id: str | None, now: Callable[[], datetime]) -> None:
        """看到一个 chunk：换了一次调用（id 变了）就从现在重新计时。"""
        if msg_id and msg_id != self._id:
            self._id = msg_id
            self.started = now()
            self.spoke = False

    def restart(self, at: datetime) -> None:
        """节点有了结果：下一次模型调用从这之后开始。"""
        self.started = at
        self.spoke = False
        self._id = None


def _from_messages(
    chunk: Any,
    events: EventFactory,
    answer: Answer,
    depth: int,
    *,
    thinking: Thinking,
    now: datetime,
    call: _ModelCall,
) -> list[TraceEvent]:
    """token 级增量 → thinking.delta / thinking.completed / message.delta。

    ★ 只取 AIMessageChunk 的文本：ToolMessage 也走这条流，
      其 content 是工具返回值，混进正文会让用户看到一堆 JSON。

    ★ depth > 0 的一律丢弃：那是子智能体的内部输出。混进主正文会让用户
      看到一段突然冒出来、与上下文无关的话。子智能体的产出通过 task 工具
      的返回值回到主 agent，最终体现在 subagent.finished 里。

    ★ 思考在签名到达、第一条正文、第一个工具调用参数时封口（哪个先到算哪个）：思考完紧跟着
      流式输出很长的工具参数时，用时不能把写参数的时间算进去。
    ★ 开口（正文 / 工具调用）之后到的签名是前面那块思考迟到的，不开新块（见 _ModelCall.spoke）。
    """
    if depth > 0:
        return []
    msg = chunk[0] if isinstance(chunk, tuple) else chunk
    if not isinstance(msg, AIMessageChunk):
        return []
    out: list[TraceEvent] = []
    if reasoning := extract_thinking(msg.content):
        out.extend(events.make(kind, data) for kind, data in thinking.add(reasoning, now))
    signal = thinking_signal(msg.content)
    if signal != "none" and not call.spoke:
        thinking.begin(call.started)  # 已经在思考的不变；没有思考正文的从调用开始算
    delta = extract_text(msg.content)
    if signal == "signature" or delta or msg.tool_call_chunks:
        out.extend(events.make(kind, data) for kind, data in thinking.seal(now))
    if delta or msg.tool_call_chunks:
        call.spoke = True
    if not delta:
        return out
    answer.append(delta)
    # ★ 带上段号：前端要边流边分段，不能等 message.completed 才知道
    #   哪句是过程、哪句是结论。
    out.append(events.make(EventType.MESSAGE_DELTA, {"text": delta, "block": answer.index}))
    return out


def _subagent_started(call: dict[str, Any]) -> dict[str, Any]:
    """task 工具调用 → subagent.started 的 data（文档 §4.2）。"""
    args = call.get("args")
    task = ""
    title = ""
    name = ""
    if isinstance(args, dict):
        # task 是 SubAgent 真正收到的任务书（与 SubAgentMiddleware 交给 spawner 的同一份），
        # title 是模型给的短标题
        task = task_brief(args)
        title = str(args.get("description", ""))
        name = str(args.get("subagent_type", ""))
    return {
        # 用 tool_call_id 当 subagent_run_id：它同时出现在 task 的调用与返回上，
        # 是唯一能把 started/finished 可靠配对的键（子图命名空间不行，见文档）。
        "subagent_run_id": call.get("call_id", ""),
        "name": name,
        "title": title,
        "task": task,
    }


def _from_updates(
    chunk: Any,
    events: EventFactory,
    depth: int,
    answer: Answer,
    settled: Collection[str] = frozenset(),
    *,
    announced: set[str] | None = None,
    abandoned: Collection[str] = frozenset(),
    mcp: Mapping[str, tuple[str, str]] | None = None,
) -> list[TraceEvent]:
    """节点状态更新 → 工具 / 待办 / 子智能体事件。

    事件只描述**本段发起的调用**，按 tool_call_id 判断（三个集合的来历见 run()）：
      started  已在 announced 里的不报；报了就记进 announced（就地更新）
      结果     settled 里的（已报过）与 abandoned 里的（被放弃的历史调用）不报

    ★ 不按节点名过滤：TodoListMiddleware.after_model 会**新增**并行 write_todos 的错误
      结果，它们属于本段的调用，必须照常发 tool.failed。

    file.written 不在这里：文件写入不经过 graph state（工作区在对象存储），
    由 FilesystemMiddleware 经 custom stream 补发。

    mcp：本智能体的 MCP 工具（模型侧名 → (server, 线上名)）。它们的 tool.started 带上
    source=mcp、server、tool，前端按字段显示「调用 server · tool」。
    """
    if announced is None:
        announced = set()
    mcp = mcp or {}
    out: list[TraceEvent] = []
    for _node, payload in _node_updates(chunk):
        for message in payload.get("messages") or []:
            for call in tool_calls_from(message):
                if call_id := call.get("call_id"):
                    if call_id in announced:
                        continue  # 之前的 run / 段或本段早先报过（见 run() 里 announced 的说明）
                    announced.add(call_id)
                # ★ 调工具 = 这一轮说完了。主 agent 的话才分段：depth>0 是
                #   子智能体的内部工具，它的文本压根不进主正文。
                if depth == 0:
                    answer.seal()
                # 主 agent 调 task = 委派，不是普通工具调用
                if depth == 0 and call.get("name") == SUBAGENT_TOOL:
                    out.append(
                        events.make(EventType.SUBAGENT_STARTED, _subagent_started(call), depth)
                    )
                else:
                    if (origin := mcp.get(str(call.get("name")))) is not None:
                        call = {**call, "source": "mcp", "server": origin[0], "tool": origin[1]}
                    out.append(events.make(EventType.TOOL_STARTED, call, depth))

            if (result := tool_result_from(message)) and result.get("call_id") in settled:
                continue  # 续跑时原样返回的已完成调用（见 run() 里 settled 的说明）
            if result and result.get("call_id") in abandoned:
                continue  # 补丁给被放弃的历史调用补的「已取消」（见 run() 里 abandoned 的说明）
            if result:
                failed = result.get("status") == "error"
                if depth == 0 and result.get("name") == SUBAGENT_TOOL:
                    # ★ 委派挂起时没有 tool 消息（只登记 waiting_on），所以这里不会
                    #   发出「还没完成」的 finished —— 卡片停在 started 的「运行中」，
                    #   续跑填进结论时才发这一条。
                    payload = {
                        "subagent_run_id": result.get("call_id", ""),
                        "failed": failed,
                        **result,
                    }
                    out.append(events.make(EventType.SUBAGENT_FINISHED, payload, depth))
                else:
                    out.append(
                        events.make(
                            EventType.TOOL_FAILED if failed else EventType.TOOL_COMPLETED,
                            result,
                            depth,
                        )
                    )

        # 契约规则 1：todos 是全量快照，前端不做 diff 合并
        if (todos := payload.get("todos")) is not None:
            out.append(events.make(EventType.TODOS_UPDATED, {"todos": todos}, depth))

    return out
