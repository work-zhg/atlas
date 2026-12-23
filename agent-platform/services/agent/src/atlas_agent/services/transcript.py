"""TranscriptView：消息表 →
界面的「一轮一条」（c4-model/agent/conversation/code-conversation-thread.html）。
"""

from __future__ import annotations

from ..db.models import Message
from ..schemas.thread import MessageOut

__all__ = ["TranscriptView"]


class TranscriptView:
    @staticmethod
    def fold(rows: list[Message]) -> list[MessageOut]:
        """把同一个 run 里的多条助手消息折成一条 —— 对外仍是「一轮一条」。

        ★ 为什么需要这一层投影。message 表存的是**执行的事实**：模型在一轮里
          说几次话就是几条 assistant 消息（每次调工具前一段），中间还夹着工具
          结果。那是模型侧需要的形状（domain/messages.py）。

          而前端的 MessageStream 假定「一轮一条助手消息，content 里的多个 text
          block 是分段」—— 末段当结论正常显示，前面的段弱化成过程性发言。不折
          的话，每条消息各自只有一段，于是每一段都被当成结论，过程性发言的弱化
          全部失效（视觉上是一堆并列的、带头像和时间戳的气泡）。

        ★ 顺便丢掉 tool_use block。前端的 blocksOf 只认 text，本来就会忽略它 ——
          这里显式滤掉是为了不把执行细节送到网线上（一次 write_file 的 input 可能
          是整个文件内容）。

        ★ 分页边界切开一轮时，那一轮会显示成两条。罕见（limit 默认 50）且无害，
          不值得为它引入跨页的状态。
        """
        ordered = list(reversed(rows))  # 入参是倒序（最新在前），折叠按时间正序做
        folded: list[MessageOut] = []
        for row in ordered:
            blocks = [
                block
                for block in (row.content if isinstance(row.content, list) else [])
                if isinstance(block, dict) and block.get("type") != "tool_use"
            ]
            previous = folded[-1] if folded else None
            mergeable = (
                previous is not None
                and row.role == "assistant"
                and previous.role == "assistant"
                # run_id 为 None 的历史消息不参与折叠：没有它就无法判断「同一轮」，
                # 而按相邻就折会把两轮的回答粘在一起。
                and row.run_uuid is not None
                and previous.run_id == row.run_uuid
            )
            if mergeable and previous is not None:
                folded[-1] = previous.model_copy(update={"content": [*previous.content, *blocks]})
                continue
            folded.append(
                MessageOut(
                    id=row.message_uuid,
                    thread_id=row.thread_uuid,
                    run_id=row.run_uuid,
                    role=row.role,  # type: ignore[arg-type]
                    content=blocks,
                    created_at=row.created_at,
                )
            )
        folded.reverse()  # 还原成倒序，契约不变
        return folded
