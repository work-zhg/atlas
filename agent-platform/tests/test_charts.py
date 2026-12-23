"""图表组件（c4-model/agent/chart/design-chart.html）：目录、取数、出图、工具交付，以及 CLI 把图表按
调用 id 补进 tool.completed。"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import boto3
import pytest
from atlas_agent.charts import ChartContext, ChartTool, RenderChartArgs
from atlas_agent.charts.catalog import ChartCatalog
from atlas_agent.charts.data import ChartDataLoader, DataLimits
from atlas_agent.charts.render import SNAPSHOT_MAX_BYTES, ChartRejected, ChartRendered, ChartService
from atlas_agent.cli.permission import PermissionAsk, PermissionDesk
from atlas_agent.cli.translate.acp_v1 import CliUpdateTranslator
from atlas_agent.cli.translate.platform_results import PlatformToolResults
from atlas_agent.providers.filesystem import PathEscape, Workspace
from atlas_agent.providers.filesystem.workspace import FileTooLarge
from atlas_engine.contracts import InvalidSpec, ToolEffect
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, CliSpec, ModelSpec
from atlas_engine.contracts.tool_names import CHART_TOOL, RENDER_CHART
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY
from moto import mock_aws

SALES = [
    {"month": f"{m}月", "region": r, "amount": 10 * m + i}
    for m in range(1, 13)
    for i, r in enumerate(["华东", "华南", "华北"])
]


class Files:
    """会话工作区的替身：路径 → 字节。"""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files

    async def aread_bytes(self, path: str, *, max_bytes: int) -> bytes:
        if path.startswith("../"):
            raise PathEscape(f"路径越出了可用的目录：{path!r}")
        if path not in self.files:
            raise FileNotFoundError(path)
        data = self.files[path]
        if len(data) > max_bytes:
            raise FileTooLarge(path, len(data), max_bytes)
        return data


async def render(files: Any = None, **arguments: Any) -> ChartRendered | ChartRejected:
    return await ChartService().render(RenderChartArgs.parse(arguments), files)


def rejected(outcome: ChartRendered | ChartRejected) -> str:
    assert isinstance(outcome, ChartRejected), outcome
    return outcome.receipt


# ──────────────────────────────────────────────── 出图：画成了


async def test_a_line_chart_is_frozen_into_a_full_config() -> None:
    out = await render(
        type="Line",
        title="2026 年各地区月销售额",
        data=SALES,
        xField="month",
        yField="amount",
        colorField="region",
        options={"axis": {"y": {"title": "万元"}}},
    )
    assert isinstance(out, ChartRendered)
    snap = out.snapshot.to_json()
    assert snap["kind"] == "Line" and snap["rows"] == 36 and snap["catalog_version"] == "2.6"
    assert snap["config"]["xField"] == "month" and snap["config"]["axis"] == {
        "y": {"title": "万元"}
    }
    assert snap["config"]["data"][0] == {"month": "1月", "region": "华东", "amount": 10}
    assert snap["columns"] == [
        {"name": "month", "type": "text"},
        {"name": "region", "type": "text"},
        {"name": "amount", "type": "number"},
    ]
    assert 0 < snap["bytes"] <= SNAPSHOT_MAX_BYTES
    # 宽高、主题不在快照里：界面统一定
    assert not {"width", "height", "theme", "autoFit"} & set(snap["config"])
    assert "折线图《2026 年各地区月销售额》" in out.receipt and "36 行" in out.receipt
    assert "3 个分组" in out.receipt and "直接说结论" in out.receipt


async def test_csv_numbers_become_numbers_only_for_value_slots() -> None:
    files = Files({"reports/monthly.csv": "﻿year,amount\n2024,82\n2025,\n2026,96.5\n".encode()})
    out = await render(
        files, type="Column", data_file="reports/monthly.csv", xField="year", yField="amount"
    )
    assert isinstance(out, ChartRendered)
    data = out.snapshot.config["data"]
    # 横轴的年份保持文字（分类轴），数值列转成数，空单元格是 null
    assert data == [
        {"year": "2024", "amount": 82},
        {"year": "2025", "amount": None},
        {"year": "2026", "amount": 96.5},
    ]
    assert out.snapshot.origin == {"kind": "file", "path": "reports/monthly.csv"}
    assert "数据来自 reports/monthly.csv" in out.receipt


async def test_many_points_get_a_slider_and_crowded_pies_a_warning() -> None:
    rows = [{"day": f"d{i}", "v": i} for i in range(40)]
    out = await render(type="Line", data=rows, xField="day", yField="v")
    assert isinstance(out, ChartRendered) and out.snapshot.config["slider"] == {"x": {}}

    pie = await render(type="Pie", data=rows[:12], angleField="v", colorField="day")
    assert isinstance(pie, ChartRendered)
    assert pie.warnings and "合并成「其他」" in pie.receipt


async def test_heatmap_and_funnel_defaults_do_not_override_the_model() -> None:
    rows = [{"h": h, "w": w, "n": h * w} for h in range(3) for w in range(3)]
    heat = await render(type="Heatmap", data=rows, xField="h", yField="w", colorField="n")
    assert isinstance(heat, ChartRendered)
    assert heat.snapshot.config["mark"] == "cell" and heat.snapshot.config["legend"] == {}
    hidden = await render(
        type="Heatmap", data=rows, xField="h", yField="w", colorField="n", options={"legend": False}
    )
    assert isinstance(hidden, ChartRendered) and hidden.snapshot.config["legend"] is False

    stages = [{"stage": s, "users": n} for s, n in [("访问", 100), ("注册", 40), ("付费", 8)]]
    funnel = await render(type="Funnel", data=stages, xField="stage", yField="users")
    assert isinstance(funnel, ChartRendered) and funnel.snapshot.config["label"] == {
        "text": "users"
    }


async def test_dual_axes_puts_the_second_axis_on_the_right() -> None:
    rows = [{"m": "1月", "amount": 10, "growth": 3.5}, {"m": "2月", "amount": 12, "growth": 4}]
    out = await render(
        type="DualAxes",
        data=rows,
        xField="m",
        children=[{"type": "interval", "yField": "amount"}, {"type": "line", "yField": "growth"}],
    )
    assert isinstance(out, ChartRendered)
    children = out.snapshot.config["children"]
    assert children[1]["axis"] == {"y": {"position": "right"}} and "axis" not in children[0]


async def test_case_of_the_type_and_flat_options_are_forgiven() -> None:
    # 模型常把整份配置平铺着写：顶层的未知项并进 options 一起检查
    out = await render(type="column", data=SALES, xField="region", yField="amount", stack=True)
    assert isinstance(out, ChartRendered)
    assert out.snapshot.kind == "Column" and out.snapshot.config["stack"] is True


# ──────────────────────────────────────────────── 出图：退回，并说清楚


async def test_a_wrong_column_names_what_the_data_has() -> None:
    text = rejected(await render(type="Line", data=SALES, xField="month", yField="sales"))
    assert "yField 是 sales，但数据里没有这一列" in text and "month、region、amount" in text
    assert text.endswith("改好后重新调用。")


async def test_an_unknown_type_lists_the_ten_kinds() -> None:
    text = rejected(await render(type="WordCloud", data=SALES))
    assert "不支持图表类型 WordCloud" in text and "Heatmap" in text


async def test_only_the_first_category_is_reported() -> None:
    # 白名单这一类有错时不去读数据：远程取数的错误等下一次再说
    out = await render(
        type="Line",
        data={"type": "fetch", "value": "https://evil.example/x.json"},
        xField="month",
        yField="amount",
        lineStyle={"lineWidth": 2},
        tooltip={"render": "(d) => d"},
    )
    assert isinstance(out, ChartRejected)
    assert {i.category for i in out.issues} == {"option"}
    assert "lineStyle 是旧版 G2Plot 的写法" in out.receipt and "不支持 tooltip" in out.receipt
    assert "远程取数" not in out.receipt

    fetch = rejected(
        await render(
            type="Line", data={"type": "fetch", "value": "https://x"}, xField="a", yField="b"
        )
    )
    assert "不支持远程取数" in fetch


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({"meta": {"amount": {"alias": "金额"}}}, "现在用 坐标轴标题写 axis.x.title"),
        ({"legend": {"position": "bottom"}}, "现在用 legend.color.position"),
        ({"isStack": True}, "现在用 stack: true"),
        ({"axis": {"y": {"labelFormatter": "~s"}}}, "只能写函数"),
        ({"annotations": [{"type": "image", "src": "https://x"}]}, "不支持标注"),
        ({"width": 800}, "由界面统一定"),
        ({"label": {"text": "amount", "position": "middle"}}, "options.label.position 的值不对"),
        ({"innerRadius": 2}, "不认识的配置 options.innerRadius"),
        ({"axis": {"y": {"title": "x" * 51}}}, "不超过 50 字的文字"),
    ],
)
async def test_the_whitelist_says_why(options: dict[str, Any], expected: str) -> None:
    text = rejected(
        await render(type="Line", data=SALES, xField="month", yField="amount", options=options)
    )
    assert expected in text


async def test_pie_needs_its_own_fields() -> None:
    wrong = rejected(await render(type="Pie", data=SALES, xField="month"))
    assert "饼图不用 xField" in wrong
    missing = rejected(await render(type="Pie", data=SALES))
    assert "饼图要 angleField" in missing and "饼图要 colorField" in missing


async def test_a_text_value_column_points_at_the_rows() -> None:
    rows = [{"m": "1月", "v": "82"}, {"m": "2月", "v": "12%"}, {"m": "3月", "v": "n/a"}]
    text = rejected(await render(type="Line", data=rows, xField="m", yField="v"))
    assert "有 2 行不是数字（第 2、3 行）" in text and "百分号" in text


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ({}, "没给数据"),
        ({"data": SALES, "data_file": "a.csv"}, "data 和 data_file 只给一个"),
        ({"data": []}, "数据是空的"),
        ({"data": [{"month": "1月", "amount": {"v": 1}}]}, "嵌套的对象或数组"),
        ({"data": [{"month": "x" * 201, "amount": 1}]}, "超过一个单元格的上限 200 字"),
        ({"data": SALES * 28}, "超过直接给的上限 1,000 行"),
    ],
)
async def test_data_problems(arguments: dict[str, Any], expected: str) -> None:
    text = rejected(
        await render(Files({}), type="Line", xField="month", yField="amount", **arguments)
    )
    assert expected in text


@pytest.mark.parametrize(
    ("path", "files", "expected"),
    [
        ("missing.csv", {}, "文件 missing.csv 不存在"),
        ("../other/a.csv", {}, "路径越出了可用的目录"),
        ("a.xlsx", {}, "只支持 CSV 和 JSON"),
        ("a.json", {"a.json": b'{"rows": []}'}, "JSON a.json 要是对象数组"),
        ("a.csv", {"a.csv": "月份,金额\n1月,2\n".encode("gbk")}, "不是 UTF-8 编码"),
        ("big.csv", {"big.csv": b"a\n" + b"1\n" * 1_100_000}, "超过上限 2 MB"),
        ("many.csv", {"many.csv": b"month,amount\n" + b"x,1\n" * 5001}, "超过上限 5,000 行"),
    ],
)
async def test_file_problems(path: str, files: dict[str, bytes], expected: str) -> None:
    out = await render(Files(files), type="Line", data_file=path, xField="month", yField="amount")
    assert isinstance(out, ChartRejected)
    assert expected in out.receipt


async def test_without_a_workspace_only_inline_data_works() -> None:
    text = rejected(
        await render(None, type="Line", data_file="a.csv", xField="month", yField="amount")
    )
    assert "读不到工作区里的文件" in text and "用 data 直接给" in text


async def test_an_oversized_snapshot_is_rejected() -> None:
    loader = ChartDataLoader(DataLimits(inline_rows=5_000))
    rows = [{"name": "名" * 150, "v": i} for i in range(1_000)]
    out = await ChartService(loader=loader).render(
        RenderChartArgs.parse({"type": "Bar", "data": rows, "xField": "name", "yField": "v"}), None
    )
    assert isinstance(out, ChartRejected) and "超过上限 256 KB" in out.receipt


# ──────────────────────────────────────────────── 目录：说明、参数定义


def test_description_and_parameters_come_from_the_catalog() -> None:
    catalog = ChartCatalog()
    text = catalog.describe()
    for name in catalog.names():
        assert f"- {name} " in text
    assert "data_file" in text and "lineStyle" in text
    params = catalog.parameters()
    assert params["properties"]["type"]["enum"] == catalog.names()
    assert "data_file" in params["properties"]
    # 本机 CLI：平台读不到它的文件，说明和参数里都不提
    assert "data_file" not in catalog.describe(files=False)
    assert "data_file" not in catalog.parameters(files=False)["properties"]


# ──────────────────────────────────────────────── 工具交付


async def test_native_tool_returns_the_chart_as_artifact_only() -> None:
    spec = ChartTool().for_segment(ChartContext(uuid4(), uuid4(), files=None))
    assert spec.name == RENDER_CHART and spec.parameters["properties"]["type"]["enum"]
    ok = await spec.call(type="Line", data=SALES, xField="month", yField="amount")
    assert not ok.is_error and isinstance(ok.content, str) and "已在对话里展示" in ok.content
    assert ok.artifact["chart"]["kind"] == "Line"
    assert "data" not in ok.content  # 整份配置不回给模型
    bad = await spec.call(type="Line", data=SALES, xField="month", yField="nope")
    assert bad.is_error and bad.artifact is None


async def test_native_chart_reaches_tool_completed_through_the_engine() -> None:
    # 经引擎的适配器（ToolSpec → 框架工具）和事件翻译：图表在 tool.completed 的 artifact 里，
    # 模型看到的 ToolMessage.content 只有回执
    from atlas_engine.runtime.translator import tool_result_from

    from tests.fakes import invoke

    spec = ChartTool().for_segment(ChartContext(uuid4(), uuid4(), files=None))
    message = await invoke(
        spec, "toolu_7", type="Pie", data=SALES[:3], angleField="amount", colorField="region"
    )
    data = tool_result_from(message)
    assert data is not None and data["status"] == "success"
    assert data["artifact"]["chart"]["kind"] == "Pie"
    assert "已在对话里展示饼图" in message.content and "华东" not in message.content
    failed = await invoke(spec, "toolu_8", type="Pie", data=SALES[:3])
    result = tool_result_from(failed)
    assert result is not None and result["status"] == "error" and "artifact" not in result


async def test_cli_call_keeps_the_chart_out_of_the_cli_result() -> None:
    tool = ChartTool()
    defn = tool.platform_tool(files=True)
    assert defn["name"] == RENDER_CHART and defn["inputSchema"]["type"] == "object"
    ctx = ChartContext(uuid4(), uuid4(), files=None, runtime="cli")
    params = {
        "name": RENDER_CHART,
        "arguments": {
            "type": "Pie",
            "data": SALES[:3],
            "angleField": "amount",
            "colorField": "region",
        },
    }
    result = await tool.call_online(params, ctx)
    assert result.wire() == {"content": result.text, "isError": False}
    assert result.artifact is not None and result.artifact["chart"]["kind"] == "Pie"
    assert (await tool.call_online({"arguments": "x"}, ctx)).is_error


def test_chart_is_read_only_and_cli_agents_may_tick_it() -> None:
    assert TOOL_REGISTRY.effects()[RENDER_CHART] is ToolEffect.READ
    model = ModelSpec(model="m")
    cli = CliSpec(cli_type="claude-code")
    AgentSpec(
        slug="a",
        name="a",
        system_prompt="",
        model=model,
        kind="cli",
        cli=cli,
        tool_names=(CHART_TOOL,),
    ).validate()
    with pytest.raises(InvalidSpec):
        AgentSpec(
            slug="a",
            name="a",
            system_prompt="",
            model=model,
            kind="cli",
            cli=cli,
            tool_names=("filesystem",),
        ).validate()
    native = AgentSpec(slug="n", name="n", system_prompt="", model=model, tool_names=(CHART_TOOL,))
    assert TOOL_REGISTRY.unsupported(native) == []


# ──────────────────────────────────────────────── CLI：按调用 id 补进 tool.completed


def _tool_call(call_id: str, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "update": {
            "sessionUpdate": "tool_call",
            "toolCallId": call_id,
            "title": "mcp__atlas__render_chart",
            "rawInput": args,
        }
    }


def _completed(call_id: str) -> dict[str, Any]:
    return {
        "update": {
            "sessionUpdate": "tool_call_update",
            "toolCallId": call_id,
            "status": "completed",
            "content": [
                {"type": "content", "content": {"type": "text", "text": "已在对话里展示折线图"}}
            ],
        }
    }


def test_the_chart_rides_on_the_matching_tool_completed() -> None:
    platform = PlatformToolResults()
    translator = CliUpdateTranslator(platform=platform)
    args = {"type": "Line"}
    translator.update(_tool_call("toolu_01", args))
    translator.update(_tool_call("toolu_02", {"type": "Bash"}))
    platform.keep("toolu_01", RENDER_CHART, args, {"chart": {"id": "c1"}})
    other = translator.update(_completed("toolu_02"))
    assert other[0][0] is EventType.TOOL_COMPLETED and "artifact" not in other[0][1]
    [(kind, data)] = translator.update(_completed("toolu_01"))
    assert kind is EventType.TOOL_COMPLETED and data["artifact"] == {"chart": {"id": "c1"}}
    assert data["result"] == "已在对话里展示折线图"
    assert platform.unclaimed() == []


def test_without_a_call_id_the_chart_is_matched_by_tool_and_arguments() -> None:
    platform = PlatformToolResults()
    translator = CliUpdateTranslator(platform=platform)
    args = {"type": "Pie", "angleField": "v"}
    translator.update(_tool_call("toolu_09", args))
    platform.keep(None, RENDER_CHART, args, {"chart": {"id": "c9"}})
    [(_, data)] = translator.update(_completed("toolu_09"))
    assert data["artifact"] == {"chart": {"id": "c9"}}


def test_a_resent_call_keeps_only_the_latest_chart() -> None:
    platform = PlatformToolResults()
    platform.keep("toolu_1", RENDER_CHART, {}, {"chart": {"id": "old"}})
    platform.keep("toolu_1", RENDER_CHART, {}, {"chart": {"id": "new"}})
    assert platform.take("toolu_1", "", {}) == {"chart": {"id": "new"}}
    assert platform.unclaimed() == []


def test_an_unmatched_chart_is_left_unclaimed() -> None:
    platform = PlatformToolResults()
    platform.keep("toolu_x", RENDER_CHART, {"type": "Line"}, {"chart": {}})
    assert platform.take("toolu_y", "mcp__atlas__render_chart", {"type": "Bar"}) is None
    assert platform.unclaimed() == ["toolu_x"]


async def test_cli_permission_for_the_chart_is_granted_without_asking() -> None:
    class NoApprovals:
        async def check(self, **_: Any) -> str:
            raise AssertionError("画图不该登记审批")

    desk = PermissionDesk(NoApprovals(), lambda *_: None, run_id=uuid4())  # type: ignore[arg-type]
    request = {
        "toolCall": {"toolCallId": "toolu_01", "title": "mcp__atlas__render_chart"},
        "options": [
            {"optionId": "allow", "kind": "allow_once"},
            {"optionId": "reject", "kind": "reject_once"},
        ],
    }
    assert await desk.ask(PermissionAsk.of({"request": request})) == {"optionId": "allow"}


# ──────────────────────────────────────────────── 工作区：整文件读


def test_workspace_reads_whole_files_through_the_path_gate() -> None:
    import asyncio

    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="atlas-test")
        ws = Workspace(s3, bucket="atlas-test", user_id="u", thread_id=uuid4(), workspace_dir="t")
        ws.write("/reports/m.csv", "a,b\n1,2\n")

        async def go() -> None:
            assert await ws.aread_bytes("reports/m.csv", max_bytes=100) == b"a,b\n1,2\n"
            with pytest.raises(FileTooLarge):
                await ws.aread_bytes("reports/m.csv", max_bytes=3)
            with pytest.raises(FileNotFoundError):
                await ws.aread_bytes("nope.csv", max_bytes=100)
            with pytest.raises(PathEscape):
                await ws.aread_bytes("../../x.csv", max_bytes=100)

        asyncio.run(go())


def test_snapshot_is_plain_json() -> None:
    # 快照随事件落库、走 SSE：必须能原样 JSON 序列化
    import asyncio

    out = asyncio.run(render(type="Bar", data=SALES[:5], xField="region", yField="amount"))
    assert isinstance(out, ChartRendered)
    assert json.loads(json.dumps(out.snapshot.to_json()))["config"]["yField"] == "amount"
