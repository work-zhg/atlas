"""LC 消息 ⇄ 存储 blocks 的双向映射。

★ 为什么需要它：一轮的**中间消息**也要能落库再取回 —— 模型发出的 tool_use、
  以及每个工具的结果。原先只落最终正文，于是下一轮重建历史时这些全不存在。
  单轮内没问题（消息活在 LangGraph 的 state 里），但一旦一轮要分成多段执行
  （委派挂起后续跑），段之间的唯一载体就是 message 表。

  而 Anthropic 的硬要求是：带 tool_use 的 assistant turn 之后**必须**有每个
  tool_use_id 对应的 tool_result，缺一个就是 400。所以「存完整序列」不是
  优化，是分段执行能不能成立的前提。

★ 存储格式是 **Anthropic 原生 content blocks**，不是 LangChain 的序列化形式。
  message 表的承诺一直是「存 Anthropic content blocks 原始结构」（§7.4），
  而存 LC 的 model_dump 会把这张要留几年的表绑在 LangChain 的版本上 ——
  升一次大版本就要写一次数据迁移。

★ role 枚举因此一个字都不用改：Anthropic 的 tool_result 本来就是 **user**
  角色的 block，tool_use 是 assistant 的 block。区分靠 `kind` 列。

★ 纯计算层：只认 langchain_core 的消息类型，不碰 DB / ORM。`from_storage`
  接受任何有 role / kind / content 三个属性的对象（repository 传 ORM 行，
  测试传 dataclass）—— 这样映射逻辑能脱离数据库单测。存储格式本身（StoredMessage、
  kind、接管时的悬空调用）在 atlas_engine.contracts.messages，server 只认那一层。
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolCall, ToolMessage

from atlas_engine.contracts.messages import (
    INTERRUPTED_RESULT,
    KIND_CHAT,
    KIND_TOOL_RESULT,
    StoredLike,
    StoredMessage,
    interrupted_block,
)
from atlas_engine.kernel.context import SUMMARY_PREFIX
from atlas_engine.kernel.context.images import IMAGE_SEEN_ONCE_HINT

__all__ = [
    "Transcript",
    "from_storage",
    "history_messages",
    "map_messages",
    "to_storage",
    "tool_result_text",
]

#: 这些 block 类型原样保留在 assistant 的 content 里。
#:
#: ★ thinking 必须留着：开了 extended thinking 时 Anthropic 要求带 tool_use 的
#:   assistant turn 把 thinking block 原样回传。丢了轻则降级、重则 400，而
#:   两种都难查 —— 报错指向的是「消息格式」，根因却在两个 run 之前的落库。
_PRESERVED_BLOCKS = frozenset({"text", "thinking", "redacted_thinking"})


# --------------------------------------------------------------------------- 出


def to_storage(
    messages: Sequence[BaseMessage], *, waiting: Collection[str] = ()
) -> list[StoredMessage]:
    """LC 消息序列 → 待落库的行。

    ★ 连续的 ToolMessage 被**合并成一条** user/tool_result。Anthropic 要求
      一批 tool_result 处在同一个 user turn 里；拆成多条 user 消息的话，
      模型侧看到的是「工具结果之间插了几轮空对话」，而多数 provider 直接报
      格式错误。

    ★ 返回的序列保证**每个 tool_use 都有配对的 tool_result** —— 见
      `_seal_dangling_tool_calls`。这是本函数的不变量，不是调用方的责任：
      忘了补的代价发生在几分钟后的另一个 run 里，而报错只会说「消息格式
      不对」。

    ★ 唯一的例外是 `waiting`：挂起时登记在 waiting_on 里的调用（审批 / 委派还在等）。
      它们**故意**悬空，续跑时才拿到结果（contracts/suspension.py）；补成「中断」
      的话续跑后同一个调用就有两份结果。它们与 run.waiting_on 在同一个事务里落库。
    """
    return _seal_dangling_tool_calls(map_messages(messages), waiting)


def map_messages(messages: Sequence[BaseMessage]) -> list[StoredMessage]:
    """LC 消息 → 存储行，**不补悬空**（检查点用：这一刻的悬空 tool_use 只是工具还在跑）。

    要保证每个 tool_use 都有结果，用 `to_storage`。
    """
    out: list[StoredMessage] = []
    pending_results: list[dict[str, Any]] = []

    def flush_results() -> None:
        if pending_results:
            out.append(
                StoredMessage(role="user", kind=KIND_TOOL_RESULT, content=list(pending_results))
            )
            pending_results.clear()

    for message in messages:
        if isinstance(message, ToolMessage):
            pending_results.append(_tool_result_block(message))
            continue

        flush_results()

        if isinstance(message, AIMessage):
            blocks = _preserved_blocks(message.content)
            # ★ tool_use block 由 tool_calls **合成**，不从 content 里捞。
            #   Anthropic 方言下 content 里本来就有一份，OpenAI 方言下则
            #   完全没有（tool_calls 走独立字段）。统一从 tool_calls 生成，
            #   两种方言落库后长相一致 —— 否则同一个会话换个模型就读不回来。
            blocks.extend(_tool_use_block(call) for call in message.tool_calls or [])
            if blocks:
                out.append(StoredMessage(role="assistant", kind=KIND_CHAT, content=blocks))
        elif isinstance(message, HumanMessage):
            blocks = _preserved_blocks(message.content)
            if blocks:
                out.append(StoredMessage(role="user", kind=KIND_CHAT, content=blocks))
        # 其它类型（SystemMessage / RemoveMessage）不落库：system 每轮由 spec
        # 重新拼（assemble.py 是唯一装配点），RemoveMessage 是压缩的内部指令。

    flush_results()
    return out


def _seal_dangling_tool_calls(
    stored: list[StoredMessage], waiting: Collection[str] = ()
) -> list[StoredMessage]:
    """给每个没有配对结果的 tool_use 补一条 is_error 的 tool_result（`waiting` 里的除外）。"""
    out: list[StoredMessage] = []
    index = 0
    while index < len(stored):
        item = stored[index]
        out.append(item)
        index += 1

        wanted = [
            str(block.get("id") or "")
            for block in item.content
            if isinstance(block, dict) and block.get("type") == "tool_use"
        ]
        wanted = [call_id for call_id in wanted if call_id not in waiting]
        if item.role != "assistant" or not wanted:
            continue

        following = stored[index] if index < len(stored) else None
        if following is not None and following.kind == KIND_TOOL_RESULT:
            satisfied = {
                block.get("tool_use_id") for block in following.content if isinstance(block, dict)
            }
            missing = [call_id for call_id in wanted if call_id not in satisfied]
            if missing:
                # 补进**已有的那一批**，而不是另起一条 —— 同一批 tool_result
                # 必须在同一个 user turn 里。
                stored[index] = StoredMessage(
                    role=following.role,
                    kind=following.kind,
                    content=[*following.content, *(interrupted_block(i) for i in missing)],
                )
            continue

        # 后面根本没有结果那一条（一轮在工具返回前就断了）—— 整批都要补。
        out.append(
            StoredMessage(
                role="user",
                kind=KIND_TOOL_RESULT,
                content=[interrupted_block(call_id) for call_id in wanted],
            )
        )
    return out


def _preserved_blocks(content: Any) -> list[dict[str, Any]]:
    """content → 可原样保留的 blocks。str 形态包成一个 text block。"""
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    if not isinstance(content, list):
        return []
    return [
        dict(block)
        for block in content
        if isinstance(block, dict) and block.get("type") in _PRESERVED_BLOCKS
    ]


def _tool_use_block(call: ToolCall) -> dict[str, Any]:
    return {
        "type": "tool_use",
        "id": call.get("id") or "",
        "name": call.get("name") or "",
        "input": call.get("args") or {},
    }


#: 不落库的多模态块，在正文里怎么称呼
_MEDIA_NAMES = {"image": "图片", "audio": "音频", "video": "视频", "file": "文件"}


def _tool_result_block(message: ToolMessage) -> dict[str, Any]:
    return {
        "type": "tool_result",
        "tool_use_id": message.tool_call_id,
        "content": tool_result_text(message),
        "is_error": message.status == "error",
        # ★ name 是**非标准字段**，Anthropic 的 tool_result 没有它的位置。
        #   留着是因为工具名是事件流与审批里最常用的标识，而重建出的
        #   ToolMessage 一旦没有 name，「这条结果是谁的」就只能靠 id 反查
        #   上一条 assistant 消息。provider 会忽略不认识的键（实测），
        #   而我们自己读得到 —— 这个取舍比丢掉工具名划算。
        "atlas_name": message.name or "",
    }


def tool_result_text(message: ToolMessage) -> str:
    """工具结果落库的正文：文本原样；图片等多模态块只留一句「是什么、在哪」，原始数据不进库。

    ★ 不能 str(list)：那会把 base64 写成一段 Python repr，续跑从存储重建时整段当文本送给模型
      （一张截图几十万字符，2026-11-17 交还接管后一轮连压三次）。原文件还在工作区，要看再读。
    ★ tool.completed 事件的 result 也用它（translator.tool_result_from）：事件同样落库，
      打开会话时历史轨迹和 SSE 回放都要整份下载（2026-11-17 一个会话 22 张截图共 9 MB）。
    ★ 读图时附的「只在这一步可见」提醒不落库：图本来就不进库，留着它下一轮就是过期的话，
      界面上也是噪音。
    """
    content = message.content
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("text") == IMAGE_SEEN_ONCE_HINT:
            continue
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
        elif isinstance(block, dict):
            parts.append(_omitted_media(block, message))
    return "\n".join(p for p in parts if p)


def _omitted_media(block: dict[str, Any], message: ToolMessage) -> str:
    kind = str(block.get("type") or "")
    name = _MEDIA_NAMES.get(kind, kind)
    mime = block.get("mime_type")
    label = f"{name}（{mime}）" if mime else name
    path = message.additional_kwargs.get("read_file_path")
    if path:
        return f"[{label}没有存进历史：{path}。要看就重新 read_file]"
    return f"[{label}没有存进历史]"


# --------------------------------------------------------------------------- 入


def from_storage(rows: Sequence[StoredLike]) -> list[BaseMessage]:
    """存储行 → LC 消息序列。`to_storage` 的逆。

    ★ 重建出的 AIMessage 的 content 里**不放** tool_use block，工具调用只体现
      在 `tool_calls` 字段上。那是 LangChain 的标准路径，两种方言的 adapter
      都认；而把 tool_use block 塞进 content 只有 Anthropic 方言认得，换成
      OpenAI 方言的模型就会把它当成一段无意义的结构体发出去。
    """
    out: list[BaseMessage] = []
    for row in rows:
        blocks = row.content if isinstance(row.content, list) else []
        kind = getattr(row, "kind", KIND_CHAT) or KIND_CHAT
        start = len(out)

        if kind == KIND_TOOL_RESULT:
            out.extend(_tool_messages(blocks))
        elif row.role == "assistant":
            out.append(
                AIMessage(
                    content=[b for b in blocks if _is_preserved(b)],
                    tool_calls=[_tool_call(b) for b in blocks if _is_type(b, "tool_use")],
                )
            )
        else:
            out.append(HumanMessage(content=[b for b in blocks if _is_preserved(b)]))

        # ★ 行的身份只给它产出的第一条消息：一行工具结果会拆成几条 ToolMessage，同一个 id
        #   给几条的话，图的 add_messages 会按 id 把后面的当成替换、前面的就丢了。
        #   其余的由图自己分配 id
        ref = getattr(row, "ref", None)
        if ref and len(out) > start:
            out[start].id = ref
    return out


def history_messages(
    rows: Sequence[StoredLike], *, summary: str | None = None
) -> list[BaseMessage]:
    """一段的历史：存储行 → LC 消息；压缩过的早期对话以摘要打头。

    ★ 已压缩的早期消息以摘要形式回填，而不是重新送原文（上下文管理 §7.4）：不然每个 run
      都要重压一次 —— 摘要 token 重复付、提示词缓存每轮击穿。
    """
    messages = from_storage(rows)
    if summary:
        messages.insert(0, AIMessage(content=SUMMARY_PREFIX + summary))
    return messages


def _tool_messages(blocks: Sequence[Any]) -> list[ToolMessage]:
    out: list[ToolMessage] = []
    for block in blocks:
        if not _is_type(block, "tool_result"):
            continue
        out.append(
            ToolMessage(
                content=block.get("content") or "",
                tool_call_id=block.get("tool_use_id") or "",
                name=block.get("atlas_name") or None,
                status="error" if block.get("is_error") else "success",
            )
        )
    return out


def _tool_call(block: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "tool_call",
        "id": block.get("id") or "",
        "name": block.get("name") or "",
        "args": block.get("input") or {},
    }


def _is_type(block: Any, type_: str) -> bool:
    return isinstance(block, dict) and block.get("type") == type_


def _is_preserved(block: Any) -> bool:
    return isinstance(block, dict) and block.get("type") in _PRESERVED_BLOCKS


# --------------------------------------------------------------------------- sink


@dataclass
class Transcript:
    """一轮里模型与工具**实际产生**的消息，按发生顺序。

    ★ 为什么是出参而不是从事件流重建：事件流是给人看的投影。正文按
      `Answer.seal()` 的时机分段，而 seal 只在「当前段非空」时开新段 ——
      模型连着调两批工具、中间没说话时，段与 tool_use 的交织顺序就再也
      反推不出来。用它重建的消息序列会在某些模型行为下静默错位，而报错
      要等到下一段执行时 provider 回 400。

    ★ 只收 model / tools 两个节点的输出，不收中间件节点的。压缩中间件会
      改写 state 里的 messages（驱逐、换成摘要），那是**模型视角**的变化；
      落库的必须是原始全量（「压缩只改变模型视角，原始消息一条不丢」）。
    """

    messages: list[BaseMessage] = field(default_factory=list)
    #: 已经落过检查点的条数（横向扩展设计 §5.1）。之后的才是「还没落库的」。
    flushed: int = 0

    def extend(self, messages: Sequence[BaseMessage]) -> None:
        self.messages.extend(messages)

    def to_storage(self) -> list[StoredMessage]:
        return to_storage(self.messages)

    def pending_calls(self) -> set[str]:
        """发出了、但还没拿到结果的 tool_call id（只看本轮自己的消息）。"""
        wanted: set[str] = set()
        for message in self.messages:
            if isinstance(message, AIMessage):
                wanted.update(str(c.get("id") or "") for c in message.tool_calls or [])
            elif isinstance(message, ToolMessage):
                wanted.discard(message.tool_call_id)
        return wanted

    def checkpoint_rows(self) -> list[StoredMessage]:
        """取出可以落检查点的新消息，并把它们记为已落。没有就返回 []。

        两个落点，各有用处：
          · 模型刚说完（末尾是 AIMessage）—— 带 tool_use 的这条先落库，等于工具执行前的
            「意图记录」：进程在工具执行中死掉，接管者看到有调用、没结果，就补一条
            「结果未知」给模型，而不是让它不知情地再做一遍（§5.1 副作用工具的去重）。
          · 这一批工具结果收齐（末尾是 ToolMessage 且没有待返回的调用）。

        ★ **不补悬空**：用的是 map_messages 而不是 to_storage。这一刻的悬空 tool_use
          只是工具还在跑，结果马上就来；补成「中断」就把一次正常调用写成了失败。
        """
        fresh = self.messages[self.flushed :]
        if not fresh:
            return []
        if isinstance(fresh[-1], ToolMessage) and self.pending_calls():
            return []  # 一批工具的结果还没收齐：一批结果要落成一条
        self.flushed = len(self.messages)
        return map_messages(fresh)

    def remaining_rows(self, *, waiting: Collection[str] = ()) -> list[StoredMessage]:
        """段结束时还没落库的消息 —— 收尾落库用。保证每个 tool_use 都有结果。

        ★ 悬空的 tool_use 可能在**之前的检查点**里（工具执行中这一段就结束了），
          切片里看不到它，to_storage 补不上 —— 这里按 id 补「中断」结果。

        ★ `waiting`（挂起时还在等的调用）不补，见 `to_storage`。
        """
        fresh = list(self.messages[self.flushed :])
        earlier = {
            str(c.get("id") or "")
            for m in self.messages[: self.flushed]
            if isinstance(m, AIMessage)
            for c in m.tool_calls or []
        }
        for call_id in sorted((self.pending_calls() & earlier) - set(waiting)):
            fresh.append(
                ToolMessage(content=INTERRUPTED_RESULT, tool_call_id=call_id, status="error")
            )
        self.flushed = len(self.messages)
        return to_storage(fresh, waiting=waiting)

    def __bool__(self) -> bool:
        return bool(self.messages)
