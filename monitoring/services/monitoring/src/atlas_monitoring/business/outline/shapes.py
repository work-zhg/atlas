from __future__ import annotations

from typing import Annotated, Literal, NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ...configs import Level
from ..definition import Op, Remind, Span, Window
from ..model import RuleState

__all__ = [
    "BarOut",
    "Clearable",
    "FiguresOut",
    "Given",
    "HistoryOut",
    "LevelEditIn",
    "LevelIn",
    "LevelOut",
    "NotPublished",
    "NotSaved",
    "NotSwitched",
    "ProblemOut",
    "RingingOut",
    "RuleEdit",
    "RuleNew",
    "RuleOutlineOut",
    "Subject",
    "TrialNoticeOut",
    "TrialOut",
    "TryIn",
    "ValueOut",
    "WouldRingOut",
]

type Clearable = Literal["group", "only"]
type NotSaved = Literal["draft_changed", "name_taken"]
type NotPublished = Literal["draft_changed", "has_problems", "cannot_try", "switched_off"]
type NotSwitched = Literal["never_published", "has_problems"]


type Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
type Said = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
type Number = Annotated[float, Field(allow_inf_nan=False)]


class Given(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LevelIn(Given):
    """一个触发条件：多急、大于还是小于多少、通知谁。"""

    level: Level = Level.WARNING
    op: Op = Op.ABOVE
    value: Number
    channels: list[Said] = Field(default_factory=list, max_length=20)


class LevelEditIn(Given):
    """改一个触发条件，按 level 找到它，只写要改的几项；没有这一级就新加一个。"""

    level: Level
    op: Op | None = None
    value: Number | None = None
    add_channels: list[Said] = Field(default_factory=list, max_length=20)
    remove_channels: list[Said] = Field(default_factory=list, max_length=20)


class TryIn(Given):
    """要试的一个阈值。"""

    op: Op = Op.ABOVE
    value: Number


class Subject(Given):
    """盯什么：哪个数、多长时间的、按什么分开看、只看哪几个。"""

    metric: Said
    span: Span = Span.MONTH
    group: Said = ""
    within: Said = ""
    only: list[Said] = Field(default_factory=list, max_length=200)


class RuleNew(Subject):
    name: Name
    levels: list[LevelIn] = Field(min_length=1, max_length=2)
    remind: Remind = Remind.DAILY
    window: Window = Window.DAYTIME
    tell_recovery: bool = True


class RuleEdit(Given):
    """要改什么：没写的都不变。"""

    name: Name | None = None
    metric: Said | None = None
    span: Span | None = None
    group: Said | None = None
    within: Said | None = None
    only: Annotated[list[Said], Field(max_length=200)] | None = None
    clear: list[Clearable] = Field(default_factory=list)
    levels: list[LevelEditIn] = Field(default_factory=list, max_length=2)
    remove_levels: list[Level] = Field(default_factory=list)
    remind: Remind | None = None
    window: Window | None = None
    tell_recovery: bool | None = None


class ProblemOut(TypedDict):
    field: str
    message: str


class LevelOut(TypedDict):
    """一个触发条件。unreachable 是机器人停用了、收不到通知的渠道。"""

    level: Level
    op: Op
    value: float | None
    condition: str
    channels: list[str]
    unreachable: NotRequired[list[str]]


class ValueOut(TypedDict):
    name: str
    value: str | None


class HistoryOut(TypedDict):
    """过去是什么样。of 是分组时说的哪一个对象。

    盯本月时有 last_month（上月整月）；盯昨天时有 usual（近 30 天平时多少）、highest 和 highest_on。
    """

    of: NotRequired[str]
    last_month: NotRequired[str | None]
    usual: NotRequired[str]
    highest: NotRequired[str]
    highest_on: NotRequired[str]


class BarOut(TypedDict):
    """一个阈值过去会怎样。

    now 是现在有几个达到（不分组时是 0 或 1）；last_month 是分组时上月整月有几个达到。
    盯本月时，this_month_on、last_month_on 是哪一天达到，null 是没有达到；
    盯昨天时，days_in_30 是近 30 天有几天达到。分组时这三项说的是 history.of 那一个。
    """

    condition: str
    now: int
    last_month: NotRequired[int]
    this_month_on: NotRequired[str | None]
    last_month_on: NotRequired[str | None]
    days_in_30: NotRequired[int]


class WouldRingOut(TypedDict):
    """照这样发布，马上会触发哪些、通知谁。tell_at 是要等到通知时段才发，没有就是马上发。"""

    count: int
    items: list[ValueOut]
    channels: list[str]
    tell_at: NotRequired[str]


class TrialNoticeOut(TypedDict):
    title: str
    body: str


class FiguresOut(TypedDict):
    """now 是不分组时现在的数；objects 是分组时有几个对象，top 是排在最前的几个。"""

    now: NotRequired[str | None]
    objects: NotRequired[int]
    top: NotRequired[list[ValueOut]]
    history: HistoryOut


class TrialOut(TypedDict):
    """用本企业现有的数算一遍，不通知任何人。

    tried 为 false 是没有算成，why_not 写原因：不等于没有超。would_ring、notice 只有规则才有。
    """

    tried: bool
    why_not: NotRequired[str]
    data_until: NotRequired[str]
    late: NotRequired[str]
    figures: NotRequired[FiguresOut]
    bars: NotRequired[list[BarOut]]
    would_ring: NotRequired[WouldRingOut]
    notice: NotRequired[TrialNoticeOut]
    warnings: NotRequired[list[str]]


class RingingOut(TypedDict):
    """正在触发的一条告警。"""

    object: str
    level: Level
    value: str
    since: str
    silenced: bool


class RuleOutlineOut(TypedDict):
    """一条规则接着改的那一份，全部写名称。rev 是第几次修改，改和发布时要带上。

    state 是 draft 还没发布过、on 正在用、off 停用了；unpublished 是草稿和正在用的差在哪；
    trouble 是正在用的那一版算的时候出的问题。
    """

    name: str
    category: str
    can_edit: bool
    state: RuleState
    rev: int
    version_no: int
    unpublished: NotRequired[str]
    metric: str
    unit: str
    span: Span
    group: NotRequired[str]
    within: NotRequired[str]
    only: NotRequired[list[str]]
    levels: list[LevelOut]
    remind: Remind
    window: Window
    tell_recovery: bool
    problems: list[ProblemOut]
    trouble: NotRequired[str]
    ringing: list[RingingOut]
    ringing_count: int
    rang_in_30_days: int
    trial: TrialOut
    updated_by: str
    link: str | None
