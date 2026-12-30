from __future__ import annotations

from typing import Any

import pytest
from atlas_teamflow.errors import Invalid
from atlas_teamflow.outline.outline import Outline
from atlas_teamflow.outline.shapes import FieldIn, OutlineEdit, PlaceIn, RenameIn, StepIn


def step(name: str, role: str, reviewers: list[str] | None = None, **more: Any) -> StepIn:
    return StepIn(name=name, role=role, instructions=f"做好{name}", reviewers=reviewers, **more)


def contract() -> dict[str, Any]:
    outline = Outline()
    outline.apply(
        OutlineEdit(
            steps=[
                step("整理合同", "业务"),
                step("法务审查", "法务", track="1-1"),
                step("财务审查", "财务", track="1-2"),
                step("汇总意见", "法务", ["法务主管"], entry_reviewers=["法务"]),
            ],
            fields=[
                FieldIn(name="合同金额", type="number", unit="元", required_at=["发起"]),
                FieldIn(name="审查意见", type="file", required_at=["法务审查", "财务审查"]),
            ],
        )
    )
    return outline.structure


def names(outline: Outline) -> list[tuple[str, str | None]]:
    return [(s["name"], s.get("track")) for s in outline.content()["steps"]]


def key_of(structure: dict[str, Any], role: str) -> str:
    return next(key for key, name in structure["roles"].items() if name == role)


def test_a_new_flow_gets_ids_and_has_no_errors() -> None:
    s = contract()
    assert s["roles"] == {"r1": "业务", "r2": "法务", "r3": "财务", "r4": "法务主管"}
    assert s["flow"] == [
        {"type": "node", "id": "n1"},
        {"type": "parallel", "tracks": [{"nodes": ["n2"]}, {"nodes": ["n3"]}]},
        {"type": "node", "id": "n4"},
    ]
    assert s["nodes"]["n1"]["exit"] == {"roles": ["r1"], "rule": "any"}
    assert s["nodes"]["n4"]["admit"] == {"roles": ["r2"], "rule": "any"}
    assert [p for p in Outline(s).problems() if p["level"] == "error"] == []


def test_reading_gives_names_that_can_be_written_back_unchanged() -> None:
    s = contract()
    content = Outline(s).content()
    assert [f["required_at"] for f in content["fields"]] == [["发起"], ["法务审查", "财务审查"]]
    again = Outline()
    again.apply(
        OutlineEdit(
            steps=[StepIn.model_validate(x) for x in content["steps"]],
            fields=[FieldIn.model_validate(x) for x in content["fields"]],
        )
    )
    assert again.structure == s


def test_groups_side_by_side_stay_apart() -> None:
    outline = Outline()
    outline.apply(
        OutlineEdit(
            steps=[
                step("甲", "组员", track="1-1"),
                step("乙", "组员", track="1-2"),
                step("丙", "组员", track="2-1"),
                step("丁", "组员", track="2-2"),
                step("戊", "组员", track="2-2"),
            ]
        )
    )
    assert [len(x["tracks"]) for x in outline.structure["flow"]] == [2, 2]
    assert names(outline) == [
        ("甲", "1-1"), ("乙", "1-2"), ("丙", "2-1"), ("丁", "2-2"), ("戊", "2-2"),
    ]  # fmt: skip


def test_tracks_may_be_named_with_words() -> None:
    outline = Outline()
    outline.apply(
        OutlineEdit(steps=[step("甲", "组员", track="法务线"), step("乙", "组员", track="财务线")])
    )
    assert names(outline) == [("甲", "1-1"), ("乙", "1-2")]


def test_changing_one_step_keeps_everything_else() -> None:
    s = contract()
    outline = Outline(s)
    applied = outline.apply(OutlineEdit(steps=[StepIn(name="汇总意见", reviewers=["总经理"])]))
    after = outline.structure
    assert after["nodes"]["n4"]["exit"]["roles"] == ["r5"]
    assert after["roles"] == {"r1": "业务", "r2": "法务", "r3": "财务", "r5": "总经理"}
    assert applied == {"removed_steps": [], "removed_roles": ["法务主管"]}
    for nid in ("n1", "n2", "n3"):
        assert after["nodes"][nid] == s["nodes"][nid]
    assert (after["flow"], after["form"]) == (s["flow"], s["form"])
    assert s["nodes"]["n4"]["exit"]["roles"] == ["r4"]


def test_blank_values_do_not_wipe_what_was_written() -> None:
    s = contract()
    outline = Outline(s)
    outline.apply(OutlineEdit(steps=[StepIn(name="法务审查", role="", instructions=" ")]))
    assert outline.structure == s


def test_renaming_keeps_ids_and_what_points_at_them() -> None:
    s = contract()
    outline = Outline(s)
    outline.apply(
        OutlineEdit(
            steps=[StepIn(name="法务审查", new_name="条款审查")],
            fields=[FieldIn(name="审查意见", new_name="意见文件")],
            rename_roles=[RenameIn(name="法务", new_name="法律顾问")],
        )
    )
    after = outline.structure
    assert (after["nodes"]["n2"]["name"], after["roles"]["r2"]) == ("条款审查", "法律顾问")
    assert outline.content()["fields"][1]["required_at"] == ["条款审查", "财务审查"]
    assert after["form"]["rules"] == s["form"]["rules"]


def test_two_steps_can_swap_names() -> None:
    outline = Outline(contract())
    outline.apply(
        OutlineEdit(
            steps=[
                StepIn(name="法务审查", new_name="财务审查"),
                StepIn(name="财务审查", new_name="法务审查"),
            ]
        )
    )
    nodes = outline.structure["nodes"]
    assert (nodes["n2"]["name"], nodes["n3"]["name"]) == ("财务审查", "法务审查")


def test_full_order_adds_removes_and_moves() -> None:
    outline = Outline(contract())
    applied = outline.apply(
        OutlineEdit(
            steps=[step("归档", "业务")],
            order=[
                PlaceIn(step="汇总意见"),
                PlaceIn(step="整理合同"),
                PlaceIn(step="归档"),
                PlaceIn(step="法务审查"),
            ],
        )
    )
    assert applied == {"removed_steps": ["财务审查"], "removed_roles": ["财务"]}
    assert names(outline) == [
        ("汇总意见", None), ("整理合同", None), ("归档", None), ("法务审查", None),
    ]  # fmt: skip
    assert outline.structure["nodes"]["n4"]["admit"] is None
    assert outline.content()["fields"][1]["required_at"] == ["法务审查"]


def test_new_role_never_takes_over_someone_elses_assignment() -> None:
    s = contract()
    outline = Outline(s, published=s, roles_given={"r3", "r7"})
    outline.apply(OutlineEdit(steps=[StepIn(name="财务审查", role="审计", reviewers=["审计"])]))
    assert key_of(outline.structure, "审计") not in {*s["roles"], "r7"}
    back = Outline(outline.structure, published=s, roles_given={"r3"})
    back.apply(OutlineEdit(steps=[StepIn(name="财务审查", role="财务", reviewers=["财务"])]))
    assert key_of(back.structure, "财务") == key_of(s, "财务")


def test_roles_nobody_used_before_are_left_alone() -> None:
    s = contract()
    s["roles"]["r9"] = "观察员"
    outline = Outline(s)
    assert outline.content()["unused_roles"] == ["观察员"]
    outline.apply(OutlineEdit(steps=[StepIn(name="法务审查", instructions="改一改")]))
    assert outline.structure["roles"]["r9"] == "观察员"


def test_form_fields_merge_and_required_steps_move() -> None:
    outline = Outline(contract())
    outline.apply(
        OutlineEdit(
            fields=[
                FieldIn(name="合同金额", min=0, required_at=["整理合同"]),
                FieldIn(name="合同类型", type="select", options=["采购", "销售"]),
            ],
            remove_fields=["审查意见"],
        )
    )
    amount, kind = outline.content()["fields"]
    assert (amount["unit"], amount["min"], amount["required_at"]) == ("元", 0, ["整理合同"])
    assert (kind["options"], kind["required_at"]) == (["采购", "销售"], [])
    assert outline.structure["form"]["rules"] == [
        {"type": "required", "stage": "node", "node": "n1", "fields": ["field_1"]}
    ]


def test_defaults_may_be_written_as_people_write_them() -> None:
    outline = Outline(contract())
    outline.apply(
        OutlineEdit(
            fields=[
                FieldIn(name="合同金额", default="5000"),
                FieldIn(name="要盖章", type="boolean", default="是"),
                FieldIn(name="份数", type="number", default="几份"),
            ]
        )
    )
    amount, _, seal, copies = outline.content()["fields"]
    assert (amount["default"], seal["default"], copies["default"]) == (5000, True, "几份")
    said = [p["message"] for p in outline.problems() if p.get("field") == "份数"]
    assert len(said) == 1 and "默认值" in said[0]


def test_a_field_required_at_a_limited_step_becomes_editable_there() -> None:
    s = contract()
    s["form"]["rules"].append(
        {"type": "editable", "stage": "node", "node": "n1", "fields": ["field_2"]}
    )
    outline = Outline(s)
    assert outline.content()["editable_only"] == [{"step": "整理合同", "fields": ["审查意见"]}]
    outline.apply(OutlineEdit(fields=[FieldIn(name="合同金额", required_at=["整理合同"])]))
    assert outline.content()["editable_only"] == [
        {"step": "整理合同", "fields": ["审查意见", "合同金额"]}
    ]


def test_problems_say_which_step_by_name() -> None:
    s = contract()
    s["nodes"]["n2"]["instructions"] = ""
    s["form"]["rules"].append({"type": "editable", "stage": "node", "node": "n3", "fields": []})
    found = Outline(s).problems()
    assert found[0]["step"] == "法务审查"
    assert any("「财务审查」必填「审查意见」" in p["message"] for p in found)


@pytest.mark.parametrize(
    ("edit", "said"),
    [
        (OutlineEdit(steps=[step("归档", "业务")]), "order"),
        (OutlineEdit(steps=[StepIn(name="法务审查", track="2-1")]), "order"),
        (OutlineEdit(order=[PlaceIn(step="没有这步")]), "没有这步"),
        (OutlineEdit(order=[PlaceIn(step="整理合同"), PlaceIn(step="整理合同")]), "整理合同"),
        (OutlineEdit(steps=[step("归档", "业务")], order=[PlaceIn(step="整理合同")]), "归档"),
        (OutlineEdit(steps=[StepIn(name="法务审查", new_name="财务审查")]), "财务审查"),
        (OutlineEdit(rename_roles=[RenameIn(name="老板", new_name="总经理")]), "老板"),
        (OutlineEdit(fields=[FieldIn(name="新字段")]), "新字段"),
        (OutlineEdit(fields=[FieldIn(name="合同金额", required_at=["没有这步"])]), "没有这步"),
        (OutlineEdit(remove_fields=["没有这个"]), "没有这个"),
    ],
)
def test_unclear_edits_are_refused(edit: OutlineEdit, said: str) -> None:
    with pytest.raises(Invalid) as refused:
        Outline(contract()).apply(edit)
    assert said in refused.value.message


@pytest.mark.parametrize("name", ["", "整理合同"])
def test_unnamed_or_repeated_steps_must_be_named_on_the_page(name: str) -> None:
    s = contract()
    s["nodes"]["n3"]["name"] = name
    with pytest.raises(Invalid) as refused:
        Outline(s).apply(OutlineEdit(steps=[StepIn(name="汇总意见", role="业务")]))
    assert refused.value.code == "OUTLINE_UNCLEAR"
    assert "3" in refused.value.message
