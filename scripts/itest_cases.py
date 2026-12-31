#!/usr/bin/env python3
"""集成测试用例（怎么写见 docs/guides/integration-test.md）

check [产品目录…]   检查用例写得对不对，阅读页是不是新的
write [产品目录…]   重新生成每个产品的 itest/cases.html
"""

from __future__ import annotations

import html
import re
import sys
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cache, cached_property
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from annotated_types import Len
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError
from sqlalchemy import CheckConstraint, Table

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_c4  # noqa: E402
import check_errors  # noqa: E402

KINDS = {"page": ("P", "页面用例"), "api": ("A", "接口用例"), "load": ("L", "压测用例")}
ROUNDS = {1: "本轮", 2: "下一轮", 3: "单独确认"}
STORES = {"对象存储", "向量库", "Redis", "沙箱", "集群", "工作空间"}
ROWS = "行数"

_SERVICES = {
    "atlas": "agent",
    "model": "modelgateway",
    "mcp": "mcpgateway",
    "uc": "usercenter",
}
_SELF_AUTH = re.compile(r"^/(llm|device|mcp/mcp)/")
_CALL = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE) (/[^\s?，。；、）]+)")
_CODE = re.compile(r"\b[A-Z]+(?:_[A-Z]+)+\b")
_ENUM = re.compile(r"\s*\(?\s*(\w+) IN \(([^)]*)\)\s*\)?\s*")
_WORD = re.compile(r"[A-Za-z_]+")
_DECLARED = re.compile(r"__tablename__ = \"(\w+)\"")
_PATHS = re.compile(r'^    "(/[^"]*)": \{(.*?)^    \};', re.S | re.M)
_METHODS = re.compile(r"^        (get|put|post|delete|patch): (?!never)", re.M)
_CASE_ID = re.compile(r"([A-Z]+)-([PAL])(\d\d)")


def _status(value: object) -> object:
    return f"返回 {value}" if type(value) is int else value


type Pair = Annotated[dict[str, Annotated[str, BeforeValidator(_status)]], Len(1, 1)]
type Expected = dict[str, str | int | bool]
type DataCheck = Annotated[dict[str, str | Expected], Len(1, 1)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Case(Strict):
    id: str
    title: str
    p: Literal["P0", "P1", "P2"]
    round: Literal[1, 2, 3] = 1
    hold: str | None = None
    goal: str
    given: str | None = None
    model: str | None = None
    data: str | Annotated[list[DataCheck], Len(1)]


class Flow(Case):
    smoke: bool = False
    kind: Literal["正向", "反向", "异常", "边界"]
    who: str
    steps: Annotated[list[Pair], Len(1)]
    upstream: str | None = None


class PageCase(Flow):
    api: list[Pair] = Field(default_factory=list)


class ApiCase(Flow):
    pass


class LoadCase(Case):
    target: str
    load: Annotated[list[str], Len(1)]
    measure: Annotated[list[str], Len(1)]
    ok: Annotated[list[str], Len(1)]
    baseline: str


CASES: Mapping[str, type[Case]] = {"page": PageCase, "api": ApiCase, "load": LoadCase}


class Module(Strict):
    code: str
    name: str
    scope: str


class Product(Strict):
    name: str
    people: dict[str, str]
    modules: list[Module]
    elsewhere: list[Pair] = Field(default_factory=list)
    environment: list[Pair]
    stop: list[str]


@dataclass(frozen=True)
class Facts:
    tables: Mapping[str, Mapping[str, Table]]
    routes: Mapping[str, Mapping[str, set[str]]]
    codes: frozenset[str]


@cache
def facts() -> Facts:
    known = check_c4.code_tables()
    tables: dict[str, dict[str, Table]] = {}
    for src in ROOT.glob("*/services/*/src"):
        names = {
            name
            for path in src.rglob("*.py")
            if "migrations" not in path.parts
            for name in _DECLARED.findall(path.read_text(encoding="utf-8"))
        }
        tables[src.parent.name] = {name: known[name] for name in names if name in known}
    routes = {
        path.name.removesuffix(".d.ts"): {
            re.sub(r"\{[^}]*\}", "{}", route): {m.upper() for m in _METHODS.findall(body)}
            for route, body in _PATHS.findall(path.read_text(encoding="utf-8"))
        }
        for path in (ROOT / "packages/api-types/src").glob("*.d.ts")
    }
    return Facts(tables, routes, _codes())


def _codes() -> frozenset[str]:
    sources = check_errors.python_sources()
    listed = check_errors.services(check_errors.error_classes(sources), sources)
    return frozenset(check_errors.shared_codes().union(*(s.listed for s in listed)))


@dataclass(frozen=True)
class Suite:
    root: Path

    @cached_property
    def product(self) -> Product:
        return Product.model_validate(_yaml(self.root / "product.yaml"))

    @cached_property
    def files(self) -> dict[tuple[str, str], Path]:
        return {
            (kind, path.stem): path
            for kind in KINDS
            for path in sorted((self.root / "cases" / kind).glob("*.yaml"))
        }

    def cases(self, kind: str, module: str) -> list[Case]:
        path = self.files.get((kind, module.lower()))
        return [CASES[kind].model_validate(raw) for raw in _yaml(path)] if path else []


def _yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def suites(names: Sequence[str] = ()) -> list[Suite]:
    roots = [path.parent for path in sorted(ROOT.glob("*/itest/product.yaml"))]
    return [Suite(root) for root in roots if not names or root.parent.name in names]


def problems(suite: Suite) -> Iterator[str]:
    where = suite.root.relative_to(ROOT)
    try:
        product = suite.product
    except ValidationError as e:
        yield from _readable(f"{where}/product.yaml", e)
        return
    modules = {module.code.lower() for module in product.modules}
    written = {name for _, name in suite.files}
    yield from (f"{where}：模块 {m} 没有写进 product.yaml" for m in sorted(written - modules))
    yield from (f"{where}：模块 {m} 一条用例都没有" for m in sorted(modules - written))
    for (kind, name), path in suite.files.items():
        file = path.relative_to(ROOT)
        expected = f"{name.upper()}-{KINDS[kind][0]}"
        for number, raw in enumerate(_yaml(path) or [], 1):
            label = f"{file} {raw.get('id')}"
            if raw.get("id") != f"{expected}{number:02d}":
                yield f"{label}：编号应该是 {expected}{number:02d}"
            try:
                case = CASES[kind].model_validate(raw)
            except ValidationError as e:
                yield from _readable(label, e)
                continue
            yield from (f"{label}：{p}" for p in case_problems(case, product, facts()))


def _readable(label: str, error: ValidationError) -> Iterator[str]:
    for e in error.errors():
        yield f"{label}：{'.'.join(str(x) for x in e['loc'])} {e['msg']}"


def case_problems(case: Case, product: Product, known: Facts) -> Iterator[str]:
    if (case.round == 3) != bool(case.hold):
        yield "round: 3 要写 hold 说明为什么单独确认，别的不写"
    if isinstance(case, Flow) and case.smoke and (case.p != "P0" or case.round != 1):
        yield "smoke: true 只能写在 P0、本轮就跑的用例上"
    if isinstance(case, Flow) and not any(p in case.who for p in product.people):
        yield f"who 里没有 product.yaml 登记的人：{case.who}"
    text = "\n".join(_texts(case.model_dump()))
    for method, path in _CALL.findall(text):
        yield from _route_problems(method, path, known)
    yield from (f"没有这个错误码：{code}" for code in sorted({*_CODE.findall(text)} - known.codes))
    for check in case.data if isinstance(case.data, list) else []:
        yield from _data_problems(check, known)


def _texts(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield str(key)
            yield from _texts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _texts(value)
    elif isinstance(node, str):
        yield node


def _route_problems(method: str, path: str, known: Facts) -> Iterator[str]:
    if _SELF_AUTH.match(path):
        return
    _, gateway, *rest = path.split("/")
    service = _SERVICES.get(gateway, gateway)
    if service not in known.routes:
        yield f"网关上没有 /{gateway}：{path}"
        return
    route = re.sub(r"\{[^}]*\}", "{}", "/" + "/".join(rest))
    methods = known.routes[service].get(route)
    if methods is None:
        yield f"{service} 没有这个接口：{route}"
    elif method not in methods:
        yield f"{service} 的 {route} 不支持 {method}，只有 {'、'.join(sorted(methods))}"


def _data_problems(check: Mapping[str, str | Expected], known: Facts) -> Iterator[str]:
    [(target, expected)] = check.items()
    name, _, which = target.partition(" ")
    if name in STORES:
        if not isinstance(expected, str):
            yield f"{name} 的检查写成一句话"
        return
    service, _, table_name = name.partition(".")
    table = known.tables.get(service, {}).get(table_name)
    if table is None:
        yield f"没有这张表：{name}（写成 服务.表名，或者 {'、'.join(sorted(STORES))}）"
        return
    if not which:
        yield f"{name} 后面要写查哪些行"
    if isinstance(expected, str):
        yield f"{name} 要写成字段和期望的值"
        return
    allowed = _enums(table)
    for column, value in expected.items():
        if column == ROWS:
            continue
        if column not in table.columns:
            yield f"{name} 没有字段 {column}"
        elif (
            isinstance(value, str)
            and _WORD.fullmatch(value)
            and value not in allowed.get(column, {value})
        ):
            yield f"{name}.{column} 不会是 {value}，只有 {'、'.join(sorted(allowed[column]))}"


def _enums(table: Table) -> dict[str, set[str]]:
    return {
        only[1]: set(re.findall(r"'([^']*)'", only[2]))
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
        and (only := _ENUM.fullmatch(str(constraint.sqltext)))
    }


_STYLE = """
:root{--bg:#fff;--fg:#1f2328;--muted:#59636e;--border:#d1d9e0;--head:#f6f8fa;--accent:#0969da;
--P:#ddf4ff;--A:#fff8c5;--L:#fbefff;--bad:#cf222e}
@media(prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;--muted:#9198a1;--border:#3d444d;
--head:#151b23;--accent:#4493f8;--P:#12263f;--A:#2b2111;--L:#271a36;--bad:#f85149}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:14px/1.7 -apple-system,BlinkMacSystemFont,"PingFang SC","Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 24px 80px}
h1{font-size:25px;margin:0 0 4px}h2{font-size:19px;margin:38px 0 10px}
h3{font-size:15.5px;margin:26px 0 8px}.muted{color:var(--muted)}a{color:var(--accent)}
table{width:100%;border-collapse:collapse;margin:8px 0 14px}
th,td{border:1px solid var(--border);padding:6px 9px;text-align:left;vertical-align:top;
overflow-wrap:anywhere}th{background:var(--head);white-space:nowrap}
.bar{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--border);
padding:10px 0;z-index:2;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.bar button,.bar select,.bar input{font:inherit;color:inherit;background:var(--bg);
border:1px solid var(--border);border-radius:6px;padding:4px 11px}
.bar button[aria-pressed=true]{background:var(--accent);border-color:var(--accent);color:#fff}
.bar input{min-width:190px;flex:1}
details{border:1px solid var(--border);border-radius:8px;margin:8px 0;scroll-margin-top:110px}
summary{cursor:pointer;padding:9px 13px;display:flex;gap:9px;align-items:baseline;flex-wrap:wrap}
details[open]>summary{border-bottom:1px solid var(--border);background:var(--head)}
.in{padding:10px 14px 4px}.id{font-weight:600;font-family:ui-monospace,Menlo,monospace}
.tag{font-size:12px;border:1px solid var(--border);border-radius:9px;padding:0 8px}
.tag.P0{color:var(--bad);border-color:var(--bad);font-weight:600}
.tag.P{background:var(--P)}.tag.A{background:var(--A)}.tag.L{background:var(--L)}
dl{display:grid;grid-template-columns:92px 1fr;gap:4px 12px;margin:0 0 10px}
dt{color:var(--muted)}dd{margin:0;overflow-wrap:anywhere}
code{font:12.5px ui-monospace,Menlo,monospace;background:var(--head);padding:1px 4px;
border-radius:4px}
h4{margin:12px 0 4px;font-size:13.5px}ul{margin:4px 0 12px;padding-left:20px}
.wide{overflow-x:auto}@media(max-width:700px){dl{grid-template-columns:1fr}
main{padding:18px 14px 60px}.wide table{min-width:560px}}
"""

_SCRIPT = """
const pick={kind:'',p:'',smoke:'',round:'',module:'',q:''};
const all=[...document.querySelectorAll('details.case')];
function show(){let n=0;for(const c of all){const on=['kind','p','smoke','round','module'].every(
k=>!pick[k]||c.dataset[k]===pick[k])&&(!pick.q||c.textContent.toLowerCase().includes(pick.q));
c.hidden=!on;n+=on}
for(const s of document.querySelectorAll('section.group'))
s.hidden=![...s.querySelectorAll('details.case')].some(c=>!c.hidden);
document.getElementById('count').textContent=n+' 条'}
for(const b of document.querySelectorAll('[data-pick]'))b.onclick=()=>{pick[b.dataset.pick]=b.value;
for(const o of document.querySelectorAll('[data-pick="'+b.dataset.pick+'"]'))
o.setAttribute('aria-pressed',o===b);show()};
document.getElementById('module').onchange=e=>{pick.module=e.target.value;show()};
document.getElementById('q').oninput=e=>{pick.q=e.target.value.trim().toLowerCase();show()};
document.getElementById('open').onclick=()=>{const on=all.some(c=>!c.hidden&&!c.open);
for(const c of all)if(!c.hidden)c.open=on};
const linked=document.getElementById(location.hash.slice(1));
if(linked){linked.open=true;linked.scrollIntoView()}
show();
"""


def _t(value: object) -> str:
    return html.escape(str(value))


def _table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    top = "".join(f"<th>{h}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="wide"><table><tr>{top}</tr>{body}</table></div>'


def _pairs(rows: Sequence[Mapping[str, str]], *, numbered: bool = False) -> list[list[str]]:
    out = []
    for number, pair in enumerate(rows, 1):
        [(left, right)] = pair.items()
        out.append([*([str(number)] if numbered else []), _t(left), _t(right)])
    return out


def _data(data: str | list[Any]) -> str:
    if isinstance(data, str):
        return f"<p>{_t(data)}</p>"
    rows = []
    for check in data:
        [(target, expected)] = check.items()
        name, _, which = target.partition(" ")
        values = (
            _t(expected)
            if isinstance(expected, str)
            else "<br>".join(f"<code>{_t(k)}</code> = {_t(v)}" for k, v in expected.items())
        )
        rows.append([f"<code>{_t(name)}</code>", _t(which) or "—", values])
    return _table(["查哪里", "哪些数据", "应该是"], rows)


def _facts(rows: Sequence[tuple[str, str | None]]) -> str:
    items = "".join(f"<dt>{k}</dt><dd>{_t(v)}</dd>" for k, v in rows if v)
    return f"<dl>{items}</dl>"


def _bullets(title: str, lines: Sequence[str]) -> str:
    return f"<h4>{title}</h4><ul>{''.join(f'<li>{_t(x)}</li>' for x in lines)}</ul>"


def _case(case: Case, kind: str, module: Module) -> str:
    letter = KINDS[kind][0]
    parts = [
        _facts(
            [
                ("测什么", case.goal),
                ("对象", case.target if isinstance(case, LoadCase) else None),
                ("用谁", case.who if isinstance(case, Flow) else None),
                ("事先准备", case.given),
                ("假模型", case.model),
                ("单独确认", case.hold),
            ]
        )
    ]
    if isinstance(case, Flow):
        head = ["", "调用" if isinstance(case, ApiCase) else "操作", "应该看到"]
        parts.append(f"<h4>步骤</h4>{_table(head, _pairs(case.steps, numbered=True))}")
    if isinstance(case, PageCase) and case.api:
        parts.append(f"<h4>接口核对</h4>{_table(['接口', '应该返回'], _pairs(case.api))}")
    if isinstance(case, Flow) and case.upstream:
        parts.append(f"<h4>模型或外部服务收到的</h4><p>{_t(case.upstream)}</p>")
    if isinstance(case, LoadCase):
        parts.append(_bullets("加压", case.load) + _bullets("记录", case.measure))
        parts.append(_bullets("达标", case.ok) + f"<h4>对照</h4><p>{_t(case.baseline)}</p>")
    parts.append(f"<h4>数据验证</h4>{_data(case.data)}")
    kinds = f'<span class="tag">{case.kind}</span>' if isinstance(case, Flow) else ""
    later = f'<span class="tag">{ROUNDS[case.round]}</span>' if case.round != 1 else ""
    smoke = '<span class="tag">冒烟</span>' if _smoke(case) else ""
    return (
        f'<details class="case" id="{case.id}" data-kind="{kind}" data-p="{case.p}"'
        f' data-round="{case.round}" data-module="{module.code}"'
        f' data-smoke="{"1" if _smoke(case) else ""}"><summary>'
        f'<span class="id">{case.id}</span><b>{_t(case.title)}</b>'
        f'<span class="tag {case.p}">{case.p}</span>'
        f'<span class="tag {letter}">{KINDS[kind][1]}</span>{smoke}{kinds}{later}</summary>'
        f'<div class="in">{"".join(parts)}</div></details>'
    )


def _smoke(case: Case) -> bool:
    return isinstance(case, Flow) and case.smoke


def render(suite: Suite) -> str:
    product = suite.product
    groups, rows, total = [], [], Counter[str]()
    for module in product.modules:
        found = {kind: suite.cases(kind, module.code) for kind in KINDS}
        cases = [case for kind in KINDS for case in found[kind]]
        counts = Counter({kind: len(items) for kind, items in found.items()})
        counts |= Counter(f"round{case.round}" for case in cases)
        counts |= Counter(
            p0=sum(case.p == "P0" for case in cases),
            smoke=sum(map(_smoke, cases)),
            all=len(cases),
        )
        total += counts
        rows.append([f"<b>{module.code}</b>", _t(module.name), _t(module.scope), *_counts(counts)])
        body = "".join(_case(case, kind, module) for kind in KINDS for case in found[kind])
        groups.append(
            f'<section class="group"><h3>{module.code}　{_t(module.name)}</h3>'
            f'<p class="muted">{_t(module.scope)}</p>{body}</section>'
        )
    rows.append(["<b>合计</b>", "", "", *(f"<b>{c}</b>" for c in _counts(total))])
    options = "".join(f'<option value="{m.code}">{_t(m.name)}</option>' for m in product.modules)
    picks = [
        _picks("kind", {"": "全部", **{kind: name for kind, (_, name) in KINDS.items()}}),
        _picks("p", {"": "全部级别", "P0": "P0", "P1": "P1", "P2": "P2"}),
        _picks("smoke", {"": "不限", "1": "只看冒烟"}),
        _picks("round", {"": "全部批次", **{str(k): v for k, v in ROUNDS.items()}}),
    ]
    head = ["模块", "名称", "范围", "页面", "接口", "压测", "P0", "冒烟", "本轮", "合计"]
    title = f"{_t(product.name)}测试用例"
    elsewhere = (
        f"<h2>不在这里测的</h2>{_table(['内容', '在哪里测'], _pairs(product.elsewhere))}"
        if product.elsewhere
        else ""
    )
    people = [[_t(k), _t(v)] for k, v in product.people.items()]
    environment = _table(["部分", "怎么准备"], _pairs(product.environment))
    return (
        '<!DOCTYPE html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{title}</title><style>{_STYLE}</style></head><body><main><h1>{title}</h1>"
        '<p class="muted">由 cases/ 里的用例生成，不要手改；改了用例跑 make itest-cases</p>'
        f"<h2>有多少</h2>{_table(head, rows)}"
        f"<h2>环境</h2>{environment}<h2>用到的人</h2>{_table(['人', '身份'], people)}"
        f"{_bullets('压测时遇到这些立刻停', product.stop)}{elsewhere}<h2>用例</h2>"
        f'<div class="bar">{"".join(picks)}<select id="module" aria-label="模块">'
        f'<option value="">全部模块</option>{options}</select>'
        '<input id="q" placeholder="搜编号、标题、表名、接口" aria-label="搜索">'
        '<button id="open">全部展开 / 收起</button><span class="muted" id="count"></span></div>'
        f"{''.join(groups)}</main><script>{_SCRIPT}</script></body></html>\n"
    )


def _counts(counts: Counter[str]) -> list[str]:
    return [str(counts[k] or "—") for k in ("page", "api", "load", "p0", "smoke", "round1", "all")]


def _picks(name: str, options: Mapping[str, str]) -> str:
    return "".join(
        f'<button data-pick="{name}" value="{value}" aria-pressed="{str(not value).lower()}">'
        f"{label}</button>"
        for value, label in options.items()
    )


def main(argv: Sequence[str]) -> int:
    known = {suite.root.parent.name for suite in suites()}
    if not argv or argv[0] not in ("check", "write") or not {*argv[1:]} <= known:
        print(__doc__)
        return 2
    found, count = [], 0
    for suite in suites(argv[1:]):
        wrong = list(problems(suite))
        found += wrong
        if wrong:
            continue
        page, text = suite.root / "cases.html", render(suite)
        count += sum(len(_yaml(path)) for path in suite.files.values())
        if argv[0] == "write":
            page.write_text(text, encoding="utf-8")
        elif not page.exists() or page.read_text(encoding="utf-8") != text:
            found.append(f"{page.relative_to(ROOT)} 过期了：跑 make itest-cases，和用例一起提交")
    print("\n".join(found) or f"{len(suites(argv[1:]))} 个产品、{count} 条用例都对得上代码")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
