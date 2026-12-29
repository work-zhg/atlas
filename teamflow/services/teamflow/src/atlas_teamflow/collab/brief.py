from __future__ import annotations

from collections.abc import Iterable

from atlas_base import lined, localize

from ..i18n import t
from ..process.port import WorkOrder

__all__ = ["BriefRenderer"]


class BriefRenderer:
    @staticmethod
    def render(order: WorkOrder) -> str:
        return "\n\n".join(localize(part, order.locale) for part in _parts(order))

    @staticmethod
    def render_handback(node_name: str, note: str, *, locale: str) -> str:
        said = t("brief.handback", note=note.strip() or t("brief.noNote"), node=node_name)
        return localize(said, locale)


def _parts(order: WorkOrder) -> Iterable[str]:
    again = order.round > 1
    yield t("brief.language")
    if again and order.feedback:
        yield t(
            "brief.feedback",
            node=order.node_name,
            round=order.round,
            feedback=order.feedback.strip(),
        )
        yield t("brief.revise")
    elif again:
        yield t("brief.resubmitted", node=order.node_name, round=order.round)
    if not again and order.title.strip():
        yield t("brief.goal", title=order.title.strip())
    if instructions := order.instructions.strip():
        yield t("brief.instructions", text=instructions) if again else instructions
    if order.upstream:
        files = [
            t("brief.file", path=p, node=node) for node, paths in order.upstream for p in paths
        ]
        yield t("brief.upstream", files=lined(files))
    if not again and order.materials:
        yield t("brief.materials", files="\n".join(f"- {path}" for path in order.materials))
    if order.form_filled or order.form_missing or order.form_editable:
        yield lined(_form(order))
    yield t("brief.output", node=order.node_name)


def _form(order: WorkOrder) -> Iterable[str]:
    yield t("brief.form")
    if order.form_filled:
        for label, text in order.form_filled:
            yield t("brief.formField", label=label, text=text)
    else:
        yield t("brief.formEmpty")
    if order.form_missing:
        yield t("brief.formMissing", fields=list(order.form_missing))
    if order.form_editable:
        yield t("brief.formEditable", fields=list(order.form_editable))
    elif order.form_editable is not None:
        yield t("brief.formLocked")
    if order.form_missing or order.form_editable:
        yield t("brief.formTool", process=order.process_id)
