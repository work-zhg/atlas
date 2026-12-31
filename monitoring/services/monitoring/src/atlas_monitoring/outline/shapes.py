from __future__ import annotations

from typing import Annotated, Literal, NotRequired, TypedDict

from atlas_dataviews import Cell
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..rules import CONDITIONS_MAX, Engine, Level, Remind, RuleState, Window

__all__ = [
    "ColumnIn",
    "ColumnOut",
    "ConditionEditIn",
    "ConditionIn",
    "ConditionSaidOut",
    "Given",
    "NotPublished",
    "NotSaved",
    "NotSwitched",
    "ProblemOut",
    "RingingOut",
    "RuleEdit",
    "RuleNew",
    "RuleOutlineOut",
    "TrialGiven",
    "TrialOut",
    "WouldRingOut",
]

type NotSaved = Literal["draft_changed", "name_taken"]
type NotPublished = Literal["draft_changed", "has_problems", "cannot_try", "switched_off"]
type NotSwitched = Literal["never_published", "has_problems"]

type RuleName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
]
type Said = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
type Query = Annotated[str, StringConstraints(min_length=1, max_length=20_000)]
type When = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class Given(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ColumnIn(Given):
    """给结果里的一列起个好认的名称、写上单位；没写的用视图里的。"""

    name: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    title: Annotated[str, StringConstraints(max_length=60)] | None = None
    unit: Annotated[str, StringConstraints(max_length=12)] | None = None


class ConditionIn(Given):
    """一个触发条件：用结果里的列写判断，选级别，写通知谁。"""

    when: When
    level: Level = Level.WARNING
    channels: list[Said] = Field(default_factory=list, max_length=20)
    hold_minutes: Annotated[int, Field(ge=0, le=1440)] = 0


class ConditionEditIn(Given):
    """channels 不写就沿用原来的：先找判断一样的那个条件，再找同一个级别的，再找同一个位置的。"""

    when: When
    level: Level = Level.WARNING
    channels: Annotated[list[Said], Field(max_length=20)] | None = None
    hold_minutes: Annotated[int, Field(ge=0, le=1440)] = 0


class TrialGiven(Given):
    source: Engine = Engine.SQL
    query: Query
    conditions: list[ConditionIn] = Field(default_factory=list, max_length=CONDITIONS_MAX)


class RuleNew(Given):
    name: RuleName
    source: Engine = Engine.SQL
    query: Query
    columns: list[ColumnIn] = Field(default_factory=list, max_length=50)
    conditions: list[ConditionIn] = Field(min_length=1, max_length=CONDITIONS_MAX)
    remind: Remind = Remind.DAILY
    window: Window | None = None
    tell_recovery: bool = True


class RuleEdit(Given):
    """要改什么：没写的都不变。conditions 写改好以后的全部条件。"""

    name: RuleName | None = None
    query: Query | None = None
    columns: list[ColumnIn] = Field(default_factory=list, max_length=50)
    conditions: (
        Annotated[list[ConditionEditIn], Field(min_length=1, max_length=CONDITIONS_MAX)] | None
    ) = None
    remind: Remind | None = None
    window: Window | None = None
    tell_recovery: bool | None = None


class ProblemOut(TypedDict):
    field: str
    message: str


class ColumnOut(TypedDict):
    """kind 是 number 的能比大小，text 的只能判断等不等，也是认出对象的那几列。"""

    name: str
    kind: Literal["text", "number"]
    title: str
    unit: str


class ConditionSaidOut(TypedDict):
    """unreachable 是机器人停用了、收不到通知的渠道。"""

    when: str
    text: str
    level: Level
    hold_minutes: int
    channels: list[str]
    unreachable: NotRequired[list[str]]


class RingingOut(TypedDict):
    object: str
    level: Level
    value: str
    since: str
    silenced: bool


class WouldRingOne(TypedDict):
    object: str
    level: Level
    value: str


class WouldRingOut(TypedDict):
    """照这样发布马上会触发的，已经在触发的不算。tell_at 是要等到什么时候才发，没有就是马上发。"""

    count: int
    objects: list[WouldRingOne]
    channels: list[str]
    tell_at: NotRequired[str]


class TrialOut(TypedDict):
    """用现有的数算一遍。tried 为 false 是没有算成，不等于没有超。

    rows 是结果的前几行，count 是一共几行。unpriced 是有调用但没有设单价的模型，它们的费用按 0 算。
    """

    tried: bool
    why_not: NotRequired[str]
    count: NotRequired[int]
    columns: NotRequired[list[ColumnOut]]
    rows: NotRequired[list[dict[str, Cell]]]
    data_until: NotRequired[str | None]
    would_ring: NotRequired[WouldRingOut]
    problems: NotRequired[list[ProblemOut]]
    unpriced: NotRequired[list[str]]


class RuleOutlineOut(TypedDict):
    """规则接着改的那一份。rev 改和发布时要带上；unpublished 是草稿和正在用的差在哪。"""

    name: str
    source: Engine
    builtin: bool
    state: RuleState
    rev: int
    version_no: int
    query: str
    columns: list[ColumnOut]
    conditions: list[ConditionSaidOut]
    remind: Remind
    window: Window
    tell_recovery: bool
    problems: list[ProblemOut]
    ringing: list[RingingOut]
    ringing_count: int
    rang_in_30_days: int
    trial: TrialOut
    updated_by: str
    link: str | None
    trouble: NotRequired[str]
    unpublished: NotRequired[str]
