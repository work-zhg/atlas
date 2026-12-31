from __future__ import annotations

from typing import Annotated, Literal, NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..dashboards import FilterKind, Status
from ..datasets import DataType, TimeGrain
from ..query import Compare, Grain, Scalar

__all__ = [
    "ROWS",
    "ChartEditIn",
    "ChartNew",
    "ChartOutlineOut",
    "ChartTrialIn",
    "ChartType",
    "Clearable",
    "DashboardEdit",
    "DashboardFoundOut",
    "DashboardNew",
    "DashboardOutlineOut",
    "DashboardPublishedOut",
    "DashboardSavedOut",
    "DatasetFoundOut",
    "DatasetOutlineOut",
    "FilterIn",
    "FilterOffOut",
    "FilterOutlineOut",
    "FoundOut",
    "Given",
    "MetricOutlineOut",
    "NotPublished",
    "NotSaved",
    "Period",
    "ProblemOut",
    "RangeOut",
    "SampleOut",
    "SortOut",
    "Subject",
    "TimeOut",
    "WhereIn",
    "WhereOut",
    "Width",
]

ROWS = 1000

type ChartType = Literal[
    "Line",
    "Area",
    "Column",
    "Bar",
    "Pie",
    "Scatter",
    "DualAxes",
    "Funnel",
    "Radar",
    "Heatmap",
    "Kpi",
    "Table",
]
type Width = Literal["full", "two_thirds", "half", "third", "quarter"]
type Clearable = Literal["where", "sort", "limit", "top", "compare"]
type NotSaved = Literal["changed", "is_published", "name_taken"]
type NotPublished = Literal["changed", "has_problems"]

type Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
type Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
type Moment = Annotated[
    str, StringConstraints(pattern=r"^(\d{4}-\d{2}(-\d{2}(T\d{2}:\d{2})?)?)?$", max_length=16)
]


class Given(BaseModel):
    model_config = ConfigDict(extra="forbid", coerce_numbers_to_str=True)


class WhereIn(Given):
    """图上固定的筛选：只看某个维度里的哪几个；exclude 为 true 是不看这几个。"""

    field: Name
    values: list[Name] = Field(min_length=1, max_length=50)
    exclude: bool = False


class SortIn(Given):
    """按图里的哪个指标或维度排，默认从大到小。"""

    by: Name
    desc: bool = True


class Period(Given):
    """时间范围：range 是现成的一种，或者写 start、end。月写 2026-01，日写 2026-01-15。"""

    range: Name = ""
    start: Moment = ""
    end: Moment = ""


class Subject(Given):
    """画什么、怎么画。指标和维度的先后就是它们在图上的位置。"""

    type: ChartType
    dataset: Name
    metrics: list[Name] = Field(min_length=1, max_length=6)
    dims: list[Name] = Field(default_factory=list, max_length=3)
    grain: Grain | None = None
    where: list[WhereIn] = Field(default_factory=list, max_length=10)
    sort: SortIn | None = None
    limit: Annotated[int, Field(ge=1, le=5000)] | None = None
    top: Annotated[int, Field(ge=1, le=50)] | None = None
    compare: Compare | None = None


class ChartTrialIn(Subject, Period):
    pass


class ChartNew(Subject):
    title: Title
    up_is_bad: bool = False
    spark: bool = False
    stack: bool = False
    width: Width | None = None


class ChartEditIn(Given):
    """改一张图，按 title 找到它，只写要改的；列表写了就整个换掉。"""

    title: Name
    new_title: Title | None = None
    type: ChartType | None = None
    dataset: Name | None = None
    metrics: Annotated[list[Name], Field(min_length=1, max_length=6)] | None = None
    dims: Annotated[list[Name], Field(max_length=3)] | None = None
    grain: Grain | None = None
    where: Annotated[list[WhereIn], Field(max_length=10)] | None = None
    sort: SortIn | None = None
    limit: Annotated[int, Field(ge=1, le=5000)] | None = None
    top: Annotated[int, Field(ge=1, le=50)] | None = None
    compare: Compare | None = None
    up_is_bad: bool | None = None
    spark: bool | None = None
    stack: bool | None = None
    width: Width | None = None
    clear: list[Clearable] = Field(default_factory=list)

    @property
    def looks_only(self) -> bool:
        return not (self.model_fields_set - {"title", "new_title", "width"})


class FilterIn(Period):
    """看板最上面的一个筛选器，按 title 找；没有这个标题的就新加一个。

    kind 是 time 时间、dimension 维度。except_charts 是它不管的那几张图。
    """

    title: Title
    kind: FilterKind
    field: Name = ""
    grain: TimeGrain | None = None
    values: list[Name] = Field(default_factory=list, max_length=50)
    single: bool = False
    except_charts: Annotated[list[Name], Field(max_length=50)] | None = None


class DashboardNew(Given):
    name: Title
    group: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] = ""
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    charts: list[ChartNew] = Field(min_length=1, max_length=20)
    filters: list[FilterIn] = Field(default_factory=list, max_length=10)


class DashboardEdit(Given):
    """要改什么：没写的都不变。"""

    name: Title | None = None
    group: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = (
        None
    )
    add_charts: list[ChartNew] = Field(default_factory=list, max_length=20)
    charts: list[ChartEditIn] = Field(default_factory=list, max_length=20)
    remove_charts: list[Name] = Field(default_factory=list, max_length=50)
    order: list[Name] = Field(default_factory=list, max_length=100)
    filters: list[FilterIn] = Field(default_factory=list, max_length=10)
    remove_filters: list[Name] = Field(default_factory=list, max_length=20)


class DashboardFoundOut(TypedDict):
    """一个看板。can_edit 是用户能不能改它、发布它。"""

    name: str
    group: str | None
    state: Status
    owner: str
    can_edit: bool
    charts: int
    link: str | None


class DatasetFoundOut(TypedDict):
    """一个能用来画图的数据集。"""

    name: str
    about: str | None
    metrics: list[str]
    dims: list[str]


class FoundOut(TypedDict):
    """查找的结果。more_* 为 true 是没列全，换更具体的关键词再找。

    can_manage_datasets 为 true 的用户能在 datasets_link 的页面上建数据集、加指标。
    """

    dashboards: list[DashboardFoundOut]
    more_dashboards: NotRequired[bool]
    datasets: list[DatasetFoundOut]
    more_datasets: NotRequired[bool]
    can_manage_datasets: bool
    datasets_link: str | None


class MetricOutlineOut(TypedDict):
    """一个指标：formula 是怎么算的，type 是什么数，unit 是单位。"""

    name: str
    about: str | None
    formula: str
    type: DataType
    unit: str


class RangeOut(TypedDict):
    range: str
    name: str


class TimeOut(TypedDict):
    """时间这一列。grains 是能按什么看，空的是自动定；ranges 是现成的时间范围。

    latest 是最新的数据到哪天，null 是没有数；why_not 是没查到最新到哪天的原因。
    """

    name: str
    updated_by: TimeGrain
    grains: list[Grain]
    ranges: list[RangeOut]
    latest: NotRequired[str | None]
    why_not: NotRequired[str]


class DatasetOutlineOut(TypedDict):
    """一个数据集能画什么。values 是写了 field 时，那个维度里有哪几个。"""

    name: str
    about: str | None
    metrics: list[MetricOutlineOut]
    dims: list[str]
    time: NotRequired[TimeOut]
    values: NotRequired[list[Scalar]]
    more_values: NotRequired[bool]


class SampleOut(TypedDict):
    """真的去取了一次数。tried 为 false 是没取到，why_not 写原因：不等于没有数。

    rows 是一共几行，sample 是其中的前几行，cut 为 true 是还有更多行没取。
    period 是取的哪段时间，没有就是全部。before 是指标卡对比的那一期的数。
    data_until 是数据截至几点，late 为 true 是比平时晚了；unpriced 为 true 是有的模型没设单价，
    费用按 0 算。
    """

    tried: bool
    period: NotRequired[str]
    why_not: NotRequired[str]
    columns: NotRequired[list[str]]
    rows: NotRequired[int]
    sample: NotRequired[list[list[Scalar]]]
    cut: NotRequired[bool]
    before: NotRequired[list[list[Scalar]]]
    note: NotRequired[str]
    data_until: NotRequired[str]
    late: NotRequired[bool]
    unpriced: NotRequired[bool]


class WhereOut(TypedDict):
    field: str
    values: list[Scalar]
    exclude: bool


class SortOut(TypedDict):
    by: str
    desc: bool


class FilterOffOut(TypedDict):
    """看板上对这张图不起作用的一个筛选器，和原因。"""

    filter: str
    reason: str


class ChartOutlineOut(TypedDict):
    """看板上的一张图，全部写名称。width 是占一行的多少，写成数字时是 12 格里的几格。"""

    title: str
    type: ChartType
    dataset: str
    metrics: list[str]
    dims: list[str]
    grain: NotRequired[Grain]
    where: NotRequired[list[WhereOut]]
    sort: NotRequired[SortOut]
    limit: NotRequired[int]
    top: NotRequired[int]
    compare: NotRequired[Compare]
    up_is_bad: NotRequired[bool]
    spark: NotRequired[bool]
    stack: NotRequired[bool]
    width: Width | int
    filters_off: NotRequired[list[FilterOffOut]]
    data: NotRequired[SampleOut]


class FilterOutlineOut(TypedDict):
    """看板最上面的一个筛选器。default 是打开看板时选着什么，空的是全部。"""

    title: str
    kind: FilterKind
    field: NotRequired[str]
    grain: NotRequired[TimeGrain]
    default: str
    except_charts: NotRequired[list[str]]


class ProblemOut(TypedDict):
    """发布之前要改好的。chart 是哪张图，没有就是整个看板的。"""

    chart: NotRequired[str]
    message: str


class DashboardOutlineOut(TypedDict):
    """一个看板，全部写名称。rev 是第几次修改，改和发布时要带上。

    state 是 draft 只有负责人能看，published 本企业能用报表平台的人都能看，改了马上看到。
    private_datasets 是用到的私有数据集：没有授权的人打开看板，这几张图显示没有权限。
    """

    name: str
    group: str | None
    description: str | None
    state: Status
    rev: int
    owner: str
    can_edit: bool
    charts: list[ChartOutlineOut]
    filters: list[FilterOutlineOut]
    private_datasets: list[str]
    problems: list[ProblemOut]
    link: str | None
    edit_link: str | None


class DashboardSavedOut(DashboardOutlineOut):
    """saved 为 false 时没有保存，reason 写原因，内容是现在的看板。

    already 表示同样的看板刚才已经建好了，没有再建一个。
    """

    saved: bool
    already: NotRequired[bool]
    reason: NotRequired[NotSaved]


class DashboardPublishedOut(DashboardOutlineOut):
    """published 为 false 时没有发布，reason 写原因。already 表示之前就是发布了的。"""

    published: bool
    already: NotRequired[bool]
    reason: NotRequired[NotPublished]
