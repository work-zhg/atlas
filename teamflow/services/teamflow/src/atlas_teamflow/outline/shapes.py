from __future__ import annotations

from typing import Any, NotRequired, TypedDict

from pydantic import BaseModel, Field

from ..structure.flow import ReviewRule
from ..structure.form import FieldType, IssueLevel

__all__ = [
    "Applied",
    "ContentOut",
    "FieldIn",
    "FieldOutlineOut",
    "OutlineEdit",
    "PlaceIn",
    "ProblemOut",
    "RenameIn",
    "StageFieldsOut",
    "StepIn",
    "StepOut",
]


class StepIn(BaseModel):
    """一个步骤。改已有的步骤只写要改的几项，按 name 找到它。"""

    name: str
    new_name: str | None = None
    role: str | None = None
    instructions: str | None = None
    reviewers: list[str] | None = None
    review_rule: ReviewRule | None = None
    entry_reviewers: list[str] | None = None
    entry_rule: ReviewRule | None = None
    track: str | None = None


class PlaceIn(BaseModel):
    """完整顺序里的一个位置。"""

    step: str
    track: str | None = None


class FieldIn(BaseModel):
    """表单的一个字段。改已有的字段只写要改的几项，按 name 找到它。"""

    name: str
    new_name: str | None = None
    type: FieldType | None = None
    help: str | None = None
    options: list[str] | None = None
    unit: str | None = None
    min: float | None = None
    max: float | None = None
    precision: int | None = None
    max_length: int | None = None
    multiple: bool | None = None
    default: Any = None
    required_at: list[str] | None = None


class RenameIn(BaseModel):
    name: str
    new_name: str


class OutlineEdit(BaseModel):
    """要改什么：没写的都不变。"""

    steps: list[StepIn] = Field(default_factory=list)
    order: list[PlaceIn] | None = None
    fields: list[FieldIn] = Field(default_factory=list)
    remove_fields: list[str] = Field(default_factory=list)
    rename_roles: list[RenameIn] = Field(default_factory=list)


class StepOut(TypedDict):
    """一个步骤。track 是「第几组-第几条线」，同一组里不同的线同时进行；没有 track 的按先后做。"""

    name: str
    track: NotRequired[str]
    role: str
    instructions: str
    reviewers: list[str]
    review_rule: ReviewRule
    entry_reviewers: NotRequired[list[str]]
    entry_rule: NotRequired[ReviewRule]


class FieldOutlineOut(TypedDict):
    """表单的一个字段。required_at 是在哪几步之前必须填好。"""

    name: str
    type: FieldType
    help: NotRequired[str]
    default: NotRequired[Any]
    max_length: NotRequired[int]
    unit: NotRequired[str]
    min: NotRequired[float | None]
    max: NotRequired[float | None]
    precision: NotRequired[int]
    options: NotRequired[list[str]]
    multiple: NotRequired[bool]
    required_at: list[str]


class StageFieldsOut(TypedDict):
    step: str
    fields: list[str]


class ContentOut(TypedDict):
    """一份流程，全部写名称。editable_only 里的步骤只能改列出来的字段，没列的步骤都能改。"""

    steps: list[StepOut]
    fields: list[FieldOutlineOut]
    editable_only: NotRequired[list[StageFieldsOut]]
    unused_roles: NotRequired[list[str]]


class ProblemOut(TypedDict):
    level: IssueLevel
    step: NotRequired[str]
    field: NotRequired[str]
    message: str


class Applied(TypedDict):
    removed_steps: list[str]
    removed_roles: list[str]
