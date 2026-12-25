from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, ClassVar, Literal

from .issue import ChartIssue, IssueCategory

__all__ = [
    "BUILTIN_KINDS",
    "CATALOG_VERSION",
    "ChartCatalog",
    "ChartKind",
    "Expect",
    "FieldSlot",
    "KindDefaults",
    "OptionRule",
]

CATALOG_VERSION = "2.6"


class Expect(StrEnum):
    NUMBER = "number"
    TEXT = "text"
    ANY = "any"


@dataclass(frozen=True)
class FieldSlot:
    key: str
    label: str
    required: bool = True
    expects: Expect = Expect.ANY

    def describe(self) -> str:
        mark = "*" if self.required else ""
        return f"{self.key}{mark}（{self.label}）"


OptionKind = Literal["bool", "number", "text", "enum", "column", "object"]


@dataclass(frozen=True)
class OptionRule:
    key: str
    kind: OptionKind
    choices: tuple[str, ...] = ()
    max_len: int = 50
    low: float = 0.0
    high: float = 1.0
    children: tuple[OptionRule, ...] = ()
    falsy: bool = False


@dataclass(frozen=True)
class KindDefaults:
    slider_after: int | None = None
    warn_categories: int | None = None
    label_value: bool = False
    config: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ChartKind:
    name: str
    label: str
    use: str
    slots: tuple[FieldSlot, ...]
    options: tuple[OptionRule, ...]
    example: Mapping[str, Any]
    defaults: KindDefaults = field(default_factory=KindDefaults)
    dual: bool = False

    def slot(self, key: str) -> FieldSlot | None:
        return next((s for s in self.slots if s.key == key), None)


_POSITIONS = ("top", "bottom", "left", "right")
_LABEL_POSITIONS = ("top", "bottom", "left", "right", "inside", "outside", "spider")

_TITLE = OptionRule("title", "text", falsy=True)
_AXIS = OptionRule(
    "axis",
    "object",
    falsy=True,
    children=(
        OptionRule("x", "object", falsy=True, children=(_TITLE,)),
        OptionRule("y", "object", falsy=True, children=(_TITLE,)),
    ),
)
_AXIS_X = OptionRule(
    "axis",
    "object",
    falsy=True,
    children=(OptionRule("x", "object", falsy=True, children=(_TITLE,)),),
)
_LEGEND = OptionRule(
    "legend",
    "object",
    falsy=True,
    children=(
        OptionRule(
            "color",
            "object",
            falsy=True,
            children=(OptionRule("position", "enum", choices=_POSITIONS),),
        ),
    ),
)
_LABEL = OptionRule(
    "label",
    "object",
    falsy=True,
    children=(
        OptionRule("text", "column"),
        OptionRule("position", "enum", choices=_LABEL_POSITIONS),
    ),
)
_STACK = OptionRule("stack", "bool")
_GROUP = OptionRule("group", "bool")
_PERCENT = OptionRule("percent", "bool")
_INNER_RADIUS = OptionRule("innerRadius", "number", low=0.0, high=0.9)

_CHILD_TYPES = ("interval", "line")
_CHILD_RULES: tuple[OptionRule, ...] = (
    OptionRule("type", "enum", choices=_CHILD_TYPES),
    OptionRule("yField", "column"),
    OptionRule("colorField", "column"),
    OptionRule(
        "axis",
        "object",
        falsy=True,
        children=(
            OptionRule(
                "y",
                "object",
                falsy=True,
                children=(_TITLE, OptionRule("position", "enum", choices=("left", "right"))),
            ),
        ),
    ),
    _LABEL,
)

_X = FieldSlot("xField", "横轴")
_Y = FieldSlot("yField", "纵轴，数值", expects=Expect.NUMBER)
_COLOR = FieldSlot("colorField", "按哪一列分颜色、分组", required=False)

BUILTIN_KINDS: tuple[ChartKind, ...] = (
    ChartKind(
        name="Line",
        label="折线图",
        use="随时间的趋势",
        slots=(_X, _Y, _COLOR),
        options=(_AXIS, _LEGEND, _LABEL),
        example={
            "xField": "month",
            "yField": "amount",
            "colorField": "region",
            "options": {"axis": {"y": {"title": "万元"}}},
        },
        defaults=KindDefaults(slider_after=30),
    ),
    ChartKind(
        name="Area",
        label="面积图",
        use="趋势 + 总量，堆叠看构成",
        slots=(_X, _Y, _COLOR),
        options=(_AXIS, _LEGEND, _LABEL, _STACK, _PERCENT),
        example={
            "xField": "month",
            "yField": "amount",
            "colorField": "product",
            "options": {"stack": True},
        },
        defaults=KindDefaults(slider_after=30),
    ),
    ChartKind(
        name="Column",
        label="柱状图",
        use="几类之间比大小",
        slots=(_X, _Y, _COLOR),
        options=(_AXIS, _LEGEND, _LABEL, _STACK, _GROUP, _PERCENT),
        example={
            "xField": "region",
            "yField": "amount",
            "colorField": "quarter",
            "options": {"group": True},
        },
        defaults=KindDefaults(slider_after=30),
    ),
    ChartKind(
        name="Bar",
        label="条形图",
        use="同柱状图，类别名长或类别多",
        slots=(
            FieldSlot("xField", "类别轴"),
            FieldSlot("yField", "数值轴", expects=Expect.NUMBER),
            _COLOR,
        ),
        options=(_AXIS, _LEGEND, _LABEL, _STACK, _GROUP, _PERCENT),
        example={"xField": "product", "yField": "amount", "options": {"label": {"text": "amount"}}},
        defaults=KindDefaults(slider_after=30),
    ),
    ChartKind(
        name="Pie",
        label="饼图",
        use="占比，类别不超过 8 个",
        slots=(
            FieldSlot("angleField", "扇形大小，数值", expects=Expect.NUMBER),
            FieldSlot("colorField", "分类"),
        ),
        options=(_LEGEND, _LABEL, _INNER_RADIUS),
        example={"angleField": "amount", "colorField": "channel", "options": {"innerRadius": 0.6}},
        defaults=KindDefaults(warn_categories=8),
    ),
    ChartKind(
        name="Scatter",
        label="散点图",
        use="两个量之间的关系",
        slots=(
            _X,
            FieldSlot("yField", "纵轴"),
            _COLOR,
            FieldSlot("sizeField", "点的大小，数值", required=False, expects=Expect.NUMBER),
        ),
        options=(_AXIS, _LEGEND),
        example={
            "xField": "price",
            "yField": "sales",
            "colorField": "category",
            "sizeField": "stock",
        },
    ),
    ChartKind(
        name="DualAxes",
        label="双轴图",
        use="两个单位不同的量放一起（销售额 + 增长率）",
        slots=(_X,),
        options=(_AXIS_X, _LEGEND),
        example={
            "xField": "month",
            "children": [
                {"type": "interval", "yField": "amount"},
                {"type": "line", "yField": "growth", "axis": {"y": {"title": "增长率 %"}}},
            ],
        },
        defaults=KindDefaults(config={"legend": True}),
        dual=True,
    ),
    ChartKind(
        name="Funnel",
        label="漏斗图",
        use="各环节的转化",
        slots=(FieldSlot("xField", "环节"), FieldSlot("yField", "数量", expects=Expect.NUMBER)),
        options=(_LEGEND, _LABEL),
        example={"xField": "stage", "yField": "users"},
        defaults=KindDefaults(label_value=True),
    ),
    ChartKind(
        name="Radar",
        label="雷达图",
        use="多个维度的打分对比",
        slots=(
            FieldSlot("xField", "维度"),
            FieldSlot("yField", "分数", expects=Expect.NUMBER),
            _COLOR,
        ),
        options=(_LEGEND, _LABEL),
        example={"xField": "dimension", "yField": "score", "colorField": "team"},
    ),
    ChartKind(
        name="Heatmap",
        label="热力图",
        use="两个维度交叉的分布（星期 × 小时）",
        slots=(
            _X,
            FieldSlot("yField", "纵轴"),
            FieldSlot("colorField", "颜色深浅，数值", expects=Expect.NUMBER),
        ),
        options=(_AXIS, _LEGEND, _LABEL),
        example={"xField": "hour", "yField": "weekday", "colorField": "orders"},
        defaults=KindDefaults(config={"mark": "cell", "style": {"inset": 0.5}, "legend": {}}),
    ),
)

FIELD_KEYS = ("xField", "yField", "colorField", "angleField", "sizeField")


_UI_DECIDES = "宽高、配色、样式、动画由界面统一定，去掉这一项"
_NO_FUNCTION = "这一项只能写函数，不支持：要什么格式就在数据里先算好，单位写进坐标轴标题"


class ForbiddenOptions:
    _TOP: ClassVar[dict[str, str]] = {
        "data": "数据不写在 options 里：直接给用参数 data，给文件用 data_file",
        "tooltip": "悬停提示由界面统一定，不用写（它的 render、formatter 只能写函数，不支持）",
        "annotations": "不支持标注：标注能加载外部图片和网址",
        "children": "只有双轴图（DualAxes）用 children，写在参数 children 里",
        "slider": "缩略轴由平台按数据量自动加，不用写",
        "scrollbar": "滚动条由界面定，不用写",
        "interaction": "交互由界面统一定，去掉这一项",
        "scale": "比例尺由图表按数据定，去掉这一项；坐标轴标题写 axis.x.title / axis.y.title",
        "coordinate": "坐标系由图表类型定，去掉这一项",
        "type": "图表类型写在参数 type 里",
        "mark": "图形由图表类型定，去掉这一项",
        "encode": "这是底层 G2 的写法：字段写 xField / yField / colorField",
        "transform": "这是底层 G2 的写法：堆叠、分组、百分比写 stack / group / percent",
        "theme": _UI_DECIDES,
        "style": _UI_DECIDES,
        "width": _UI_DECIDES,
        "height": _UI_DECIDES,
        "autoFit": _UI_DECIDES,
        "animate": _UI_DECIDES,
        "padding": _UI_DECIDES,
        "margin": _UI_DECIDES,
        "inset": _UI_DECIDES,
        "renderer": "不支持",
        "plugins": "不支持",
        "radius": "饼图半径由界面定；要环形用 innerRadius",
        "statistic": "不支持（旧版 G2Plot 环形图中心的文字）",
    }
    _FUNCTIONS = frozenset(
        {
            "formatter",
            "labelFormatter",
            "valueFormatter",
            "render",
            "customContent",
            "customItems",
            "callback",
            "itemMarker",
        }
    )

    @classmethod
    def reason(cls, rel: str, key: str, *, top: bool) -> tuple[str, str] | None:
        if key in cls._FUNCTIONS:
            return f"不支持 {rel}", _NO_FUNCTION
        if key == "style":
            return f"不支持 {rel}", _UI_DECIDES
        if top and key in cls._TOP:
            return f"不支持 {rel}", cls._TOP[key]
        return None


class LegacyHints:
    _NOW: ClassVar[dict[str, str]] = {
        "isStack": "stack: true",
        "isGroup": "group: true",
        "isPercent": "percent: true",
        "meta": "坐标轴标题写 axis.x.title / axis.y.title，单位写在标题里",
        "xAxis": "axis.x",
        "yAxis": "axis.y",
        "seriesField": "colorField（按哪一列分组、分颜色）",
        "geometryOptions": "children：两组，每组 {type: interval（柱）或 line（线）, yField}",
        "legend.position": "legend.color.position",
        "label.type": "label.position",
        "label.content": "label.text（写列名）",
    }
    _STYLES = frozenset(
        {
            "lineStyle",
            "columnStyle",
            "barStyle",
            "areaStyle",
            "pointStyle",
            "pieStyle",
            "funnelStyle",
            "radarStyle",
            "smooth",
        }
    )

    @classmethod
    def hint(cls, rel: str, key: str, *, top: bool) -> tuple[str, str] | None:
        tail = ".".join(rel.split(".")[-2:])
        for legacy in (rel, tail):
            if legacy in cls._NOW:
                return f"{rel} 是旧版 G2Plot 的写法", f"现在用 {cls._NOW[legacy]}"
        if top and key in cls._STYLES:
            return f"{rel} 是旧版 G2Plot 的写法", "样式由界面统一定，去掉这一项即可"
        return None


def _expected(rule: OptionRule) -> str:
    base = {
        "bool": "true 或 false",
        "number": f"{rule.low:g} 到 {rule.high:g} 之间的数",
        "text": f"不超过 {rule.max_len} 字的文字",
        "enum": "其中之一：" + "、".join(rule.choices),
        "column": "数据里的列名",
        "object": "对象（{…}）",
    }[rule.kind]
    return f"{base}，或者 false" if rule.falsy else base


def _value_ok(rule: OptionRule, value: Any) -> bool:
    if rule.falsy and value is False:
        return True
    match rule.kind:
        case "bool":
            return isinstance(value, bool)
        case "number":
            return (
                isinstance(value, int | float)
                and not isinstance(value, bool)
                and rule.low <= value <= rule.high
            )
        case "text":
            return isinstance(value, str) and len(value) <= rule.max_len
        case "enum":
            return value in rule.choices
        case "column":
            return isinstance(value, str) and bool(value.strip())
        case "object":
            return isinstance(value, Mapping)
    return False


def _walk(
    values: Mapping[str, Any], rules: Sequence[OptionRule], *, prefix: str, rel: str
) -> list[ChartIssue]:
    issues: list[ChartIssue] = []
    by_key = {r.key: r for r in rules}
    for key, value in values.items():
        key = str(key)
        path = f"{prefix}.{key}" if prefix else key
        sub = f"{rel}.{key}" if rel else key
        blocked = LegacyHints.hint(sub, key, top=not rel) or ForbiddenOptions.reason(
            sub, key, top=not rel
        )
        if blocked is not None:
            issues.append(ChartIssue(IssueCategory.OPTION, path, *blocked))
            continue
        rule = by_key.get(key)
        if rule is None:
            allowed = "、".join(by_key) if by_key else "（这里没有能写的项）"
            issues.append(
                ChartIssue(
                    IssueCategory.OPTION, path, f"不认识的配置 {path}", f"这里能写的有：{allowed}"
                )
            )
            continue
        if not _value_ok(rule, value):
            issues.append(
                ChartIssue(IssueCategory.OPTION, path, f"{path} 的值不对", f"要是{_expected(rule)}")
            )
            continue
        if rule.kind == "object" and isinstance(value, Mapping):
            issues.extend(_walk(value, rule.children, prefix=path, rel=sub))
    return issues


class DualAxesShape:
    @staticmethod
    def check(kind: ChartKind, children: Any) -> list[ChartIssue]:
        if not kind.dual:
            return [
                ChartIssue(
                    IssueCategory.OPTION,
                    "children",
                    f"{kind.label}不用 children",
                    "只有双轴图（DualAxes）用 children",
                )
            ]
        shape_hint = (
            '写成两组：[{type: "interval", yField: "销售额列"}, '
            '{type: "line", yField: "增长率列"}]，interval 是柱、line 是线'
        )
        if not isinstance(children, list) or len(children) != 2:
            return [
                ChartIssue(
                    IssueCategory.OPTION, "children", "双轴图的 children 要正好两组", shape_hint
                )
            ]
        issues: list[ChartIssue] = []
        for i, child in enumerate(children):
            path = f"children[{i}]"
            if not isinstance(child, Mapping):
                issues.append(
                    ChartIssue(IssueCategory.OPTION, path, f"{path} 要是对象", shape_hint)
                )
                continue
            issues.extend(_walk(child, _CHILD_RULES, prefix=path, rel=f"{path}"))
            if "type" not in child:
                issues.append(
                    ChartIssue(
                        IssueCategory.OPTION,
                        f"{path}.type",
                        f"{path} 缺 type",
                        "interval（柱）或 line（线）",
                    )
                )
            if "yField" not in child:
                issues.append(
                    ChartIssue(
                        IssueCategory.FIELD,
                        f"{path}.yField",
                        f"{path} 缺 yField",
                        "写这一组画哪一列（数值列）",
                    )
                )
        return issues


class ChartCatalog:
    version = CATALOG_VERSION

    def __init__(self, kinds: Sequence[ChartKind] = BUILTIN_KINDS) -> None:
        self._kinds = {k.name: k for k in kinds}

    def kind(self, name: Any) -> ChartKind | None:
        if not isinstance(name, str):
            return None
        found = self._kinds.get(name.strip())
        if found is None:
            found = next(
                (k for k in self._kinds.values() if k.name.lower() == name.strip().lower()), None
            )
        return found

    def kinds(self) -> list[ChartKind]:
        return list(self._kinds.values())

    def names(self) -> list[str]:
        return list(self._kinds)

    def check(self, kind: ChartKind, options: Mapping[str, Any]) -> list[ChartIssue]:
        return _walk(options, kind.options, prefix="options", rel="")

    def check_children(self, kind: ChartKind, children: Any) -> list[ChartIssue]:
        return DualAxesShape.check(kind, children)

    def describe(self, *, files: bool = True) -> str:
        return ToolDescriber(self).describe(files=files)

    def parameters(self, *, files: bool = True) -> dict[str, Any]:
        return ToolDescriber(self).parameters(files=files)


class ToolDescriber:
    def __init__(self, catalog: ChartCatalog) -> None:
        self._catalog = catalog

    def describe(self, *, files: bool = True) -> str:
        data_ways = (
            "- 数据二选一：data 直接给若干行（对象数组，每行「列名 → 值」，最多 1000 行）；"
            "或 data_file 给会话工作区里 CSV / JSON 文件的路径（最多 5000 行、2 MB；"
            "CSV 第一行是列名，JSON 是对象数组）。超过 100 行先写成文件再给路径；"
            "数据再多先用命令汇总，图上也看不清。"
            if files
            else "- data：直接给若干行（对象数组，每行「列名 → 值」，最多 1000 行）。"
            "数据多就先汇总。"
        )
        kinds = "\n".join(self._describe_kind(k) for k in self._catalog.kinds())
        return f"""在对话里给用户画一张能交互的图表（ant-design-charts）。画好后用户直接在对话里看到图，你只收到一句回执；回答里不用再逐条列数据，直接说结论。

什么时候画：
- 比趋势用折线图，比大小用柱状图（类别名长或类别多用条形图），看占比用饼图（不超过 8 类，多了先合并成「其他」）。
- 数据少于 3 个点，或者用户只要一个数，不要画图。一次调用画一张图。

参数：
- type：图表类型，见下表。title：图的标题，写清是什么数据、什么范围（如「2026 年各地区月销售额」）。
{data_ways}
- 字段映射写数据里的列名，字段名和 ant-design-charts 一样：xField（横轴）、yField（纵轴，数值）、colorField（按哪一列分颜色、分组）、angleField（饼图的扇形大小）、sizeField（散点的大小）。
- options：少量显示选项（下面列的），宽高、配色、字体、动画、悬停提示由界面统一定，不要写。

图表类型（* 必填；例子省略了 type、title、data）：
{kinds}

options 的写法：
- axis：{{"x": {{"title": "月份"}}, "y": {{"title": "万元"}}}}，坐标轴标题，单位写在这里；false 不显示。
- legend：false 不显示图例；{{"color": {{"position": "bottom"}}}} 改位置（top、bottom、left、right）。
- label：{{"text": "amount"}} 在图形上显示某一列的值，position 可选 top、inside、outside 等；false 不显示。
- stack: true 堆叠；group: true 分组并排；percent: true 百分比堆叠（同时写 stack: true）。
- innerRadius：0 到 0.9，饼图挖空成环形。

注意：
- 只能写上面列出的项。不支持函数、远程取数（data 写成网址）、标注、图片。
- 用新版写法：lineStyle、meta、xAxis、seriesField、isStack 都是旧版 G2Plot 的写法，不要用。
- 要显示 12% 这样的格式，在数据里先算好（写 12），单位写进坐标轴标题。
- 画不成会告诉你哪里不对，照着改好再调一次。"""  # noqa: E501

    @staticmethod
    def _describe_kind(kind: ChartKind) -> str:
        slots = "、".join(s.describe() for s in kind.slots)
        if kind.dual:
            slots += (
                "、children*（两组图形，每组 type 为 interval 柱或 line 线、yField* 数值列、"
                "可选 colorField 和 axis.y.title；第二组的纵轴在右边）"
            )
        opts = "、".join(r.key for r in kind.options)
        example = json.dumps(kind.example, ensure_ascii=False, separators=(",", ":"))
        return (
            f"- {kind.name} {kind.label}：{kind.use}。字段 {slots}；options：{opts}。例：{example}"
        )

    def parameters(self, *, files: bool = True) -> dict[str, Any]:
        column = {"type": "string", "description": "数据里的列名"}
        props: dict[str, Any] = {
            "type": {"type": "string", "enum": self._catalog.names(), "description": "图表类型"},
            "title": {"type": "string", "description": "图的标题：什么数据、什么范围"},
            "data": {
                "type": "array",
                "items": {"type": "object"},
                "description": "直接给的数据：对象数组，每行「列名 → 值」，最多 1000 行",
            },
        }
        if files:
            props["data_file"] = {
                "type": "string",
                "description": "会话工作区里 CSV / JSON 数据文件的路径（和 data 二选一）",
            }
        for key in FIELD_KEYS:
            props[key] = dict(column)
        props["children"] = {
            "type": "array",
            "description": "只给双轴图：两组图形",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": list(_CHILD_TYPES)},
                    "yField": column,
                    "colorField": column,
                    "axis": {"type": "object"},
                },
                "required": ["type", "yField"],
            },
        }
        props["options"] = {
            "type": "object",
            "description": "显示选项：axis、legend、label、stack 等",
        }
        return {"type": "object", "properties": props, "required": ["type"]}
