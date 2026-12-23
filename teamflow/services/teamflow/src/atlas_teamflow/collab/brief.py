"""BriefRenderer：把工作单写成给数字员工的话。

流程标题和工作说明；上游最近一次提交的文件路径（不拷贝、不带上游的对话）；成员上传的参考资料；
流程表单填了的字段、这一步还要填和能改的字段（可以用 TeamFlow 的读表单、改表单工具填）；
约定产出写在「{节点名}/」下、不改上游提交的文件（有问题就提）；驳回或打回的意见；用中文说话（放最前）。
怎么措辞随智能体和技能调整，和状态机无关。
"""

from __future__ import annotations

from ..process.port import WorkOrder

__all__ = ["BriefRenderer"]


#: ★ 放最前面：放末尾时模型调工具前的话更容易说英文
#:   （11-28 在 MiniMax-M3 上对比过；放最前也只是少一些，第一句常常还是英文）
LANGUAGE = "全程用中文说话：包括每次调用工具前后说的话、过程说明和最后的回答。"


class BriefRenderer:
    """工作单 → 开工指令。纯函数，怎么措辞和状态机无关。"""

    @staticmethod
    def render(order: WorkOrder) -> str:
        parts: list[str] = [LANGUAGE]
        if order.round > 1 and order.feedback:
            parts.append(
                f"这是「{order.node_name}」的第 {order.round} 轮。评审意见：\n"
                f"{order.feedback.strip()}"
            )
            parts.append("请按意见修改，改完说明改了什么。")
        elif order.round > 1:
            parts.append(
                f"这是「{order.node_name}」的第 {order.round} 轮：上游重新提交了，"
                "请按新的输入修订你的产出。"
            )
        if order.round <= 1 and order.title.strip():
            parts.append(f"这条流程要做的事：{order.title.strip()}")
        if order.instructions.strip():
            parts.append(("工作说明：\n" if order.round > 1 else "") + order.instructions.strip())
        if order.upstream:
            lines = [f"- {path}（{name}）" for name, paths in order.upstream for path in paths]
            parts.append("上游提交的文件（在工作目录里，直接读）：\n" + "\n".join(lines))
        if order.round <= 1 and order.materials:
            lines = [f"- {path}" for path in order.materials]
            parts.append("成员上传的参考资料（在工作目录里，直接读）：\n" + "\n".join(lines))
        form = BriefRenderer._form_part(order)
        if form:
            parts.append(form)
        parts.append(
            f"产出写在工作目录的「{order.node_name}/」下。上游提交的文件不要改，觉得有问题就提出来。"
        )
        return "\n\n".join(parts)

    @staticmethod
    def _form_part(order: WorkOrder) -> str:
        """流程表单：填了的字段、这一步还要填和能改的字段。表单是空的就不写。"""
        if not (order.form_filled or order.form_missing or order.form_editable):
            return ""
        lines = ["流程表单（这一刻的值；最新的值用 TeamFlow 的 teamflow_get_form 工具读）："]
        lines += [f"- {label}：{text}" for label, text in order.form_filled] or [
            "- （还没有填的字段）"
        ]
        if order.form_missing:
            lines.append(f"这一步提交评审前还要填：{'、'.join(order.form_missing)}。")
        if order.form_editable is not None:
            lines.append(f"这一步能改的字段：{'、'.join(order.form_editable) or '（没有）'}。")
        if order.form_missing or order.form_editable:
            lines.append(
                "知道该填什么时，可以用 teamflow_update_form 工具填（按字段名称传，"
                "执行人会先确认）；"
                f"工具的 process 参数填 {order.process_id}。拿不准就在对话里给建议值，由执行人填。"
            )
        return "\n".join(lines)

    @staticmethod
    def render_handback(node_name: str, note: str) -> str:
        note = note.strip() or "（没有写说明）"
        return (
            f"执行人暂停了你一会儿，直接改了工作目录里的文件，现在让你继续。执行人的说明：\n{note}\n\n"
            f"先看一下「{node_name}/」和相关文件的当前内容，从人改过的地方接着做。"
        )
