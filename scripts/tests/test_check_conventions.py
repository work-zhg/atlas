from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "check_conventions.py"
_spec = importlib.util.spec_from_file_location("check_conventions", SCRIPT)
assert _spec is not None and _spec.loader is not None
conventions = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(conventions)

PY = "x/src/pkg/service.py"
TSX = "x/web/src/app/page.tsx"


def _py(body: str) -> list[str]:
    lines = "\n".join(f"    {line}" if line else "" for line in body.strip("\n").split("\n"))
    return conventions.check(PY, f"async def f(rows, client):\n{lines}\n")


@pytest.mark.parametrize(
    "body",
    [
        "for r in rows:\n    await client.get(r)",
        "for r in rows:\n    if r:\n        with client.x(r):\n            await client.get(r)",
        "return [await client.get(r) for r in rows]",
        "return {r: await client.get(r) for r in rows}",
        "await asyncio.gather(*(client.get(r) for r in rows))",
        "for a in A:\n    for r in rows:\n        await client.get(a, r)",
        "# 逐台连\nfor r in rows:\n    await client.get(r)",
        "for r in rows:\n    # 逐个：写在循环里面不算，要写在上面\n    await client.get(r)",
    ],
)
def test_calls_in_a_loop_are_reported(body: str) -> None:
    (found,) = _py(body)
    assert found.startswith(f"{PY}:") and "get" in found


@pytest.mark.parametrize(
    "body",
    [
        "# 逐个：不同的上游，合不成一次\nfor r in rows:\n    await client.get(r)",
        "# 逐个：理由写了\n# 两行的\nfor r in rows:\n    await client.get(r)",
        "for r in rows:  # 逐个：不同的上游\n    await client.get(r)",
        "# 逐个：不同的上游\nfound = {\n    r: await client.get(r) for r in rows\n}",
        "for part in _batches(rows, 100):\n    await client.many(part)",
        "for i in range(0, len(rows), 100):\n    await client.many(rows[i : i + 100])",
        'for table in ("a", "b"):\n    await client.delete(table)',
        "for table in _TABLES:\n    await client.delete(table)",
        "for r in rows:\n    await asyncio.to_thread(r)",
        "for r in await client.many(rows):\n    r.done = True",
        "for r in rows:\n    def later():\n        return client.get(r)",
    ],
)
def test_reasons_batches_and_fixed_lists_pass(body: str) -> None:
    assert _py(body) == []


def test_tests_and_migrations_are_not_checked() -> None:
    src = "async def f(rows, c):\n    for r in rows:\n        await c.get(r)\n"
    assert conventions.check(PY, src)
    for path in ("x/tests/test_a.py", "x/src/pkg/migrations/versions/0001.py", "x/conftest.py"):
        assert conventions.check(path, src) == []


def test_web_rules() -> None:
    bad = (
        'import {\n  Input,\n  Table,\n} from "antd";\n'
        '<Input.Search />\n<Popconfirm title="删？" />\n'
    )
    assert [m.split(": ")[0] for m in conventions.check(TSX, bad)] == [
        f"{TSX}:1", f"{TSX}:5", f"{TSX}:6",
    ]  # fmt: skip
    ok = (
        'import { type TableProps, Input } from "antd";\nimport { DataTable } from "@atlas/ui";\n'
        '{/* 未保存：编辑器里删局部内容 */}\n<Popconfirm title="删？" />\n'
    )
    assert conventions.check(TSX, ok) == []
    assert conventions.check("x/web/src/theme/tokens.ts", "export {}")
    assert conventions.check("packages/ui/src/DataTable.tsx", bad) == []


@pytest.mark.parametrize(
    ("source", "clean"),
    [
        ("<AntdApp>\n  <QueryClientProvider client={c}>{children}</QueryClientProvider>\n", False),
        ("<AntdApp>\n  <Other a={b}>\n    <QueryClientProvider client={c}>\n", False),
        ("<QueryClientProvider client={c}>\n  <AntdApp>{children}</AntdApp>\n", True),
    ],
)
def test_confirm_dialogs_can_load_data(source: str, clean: bool) -> None:
    for path in ("x/web/src/lib/providers.tsx", "packages/ops-ui/src/providers.tsx"):
        assert (conventions.check(path, source) == []) is clean


@pytest.mark.parametrize(
    "line",
    [
        "onError: (e) => message.error(e.message),",
        "message.error((err as Error).message);",
        "message.error(`没有保存成功：${e.message}`);",
        "<Alert message={q.error.message} />",
        "<Alert description={(error as Error).message} />",
        "<p>{filesQ.error?.message}</p>",
    ],
)
def test_errors_are_shown_with_the_shared_component(line: str) -> None:
    (found,) = conventions.check(TSX, line)
    assert "errorText" in found


@pytest.mark.parametrize(
    "line",
    [
        "message.error(errorText(e));",
        '<Alert message={errorText(q.error, "读取失败：")} />',
        "setErr(`应用不了：${e.message}`);",
        "<div>{issue.message}</div>",
    ],
)
def test_other_messages_are_fine(line: str) -> None:
    assert conventions.check(TSX, line) == []


@pytest.mark.parametrize(
    ("file", "source", "clean"),
    [
        ("(console)/keys/[id]/page.tsx", 'usePathParams("/keys/[id]")', True),
        ("(console)/users/[id]/page.tsx", 'usePathParams("/[list]/[id]")', True),
        ("boards/layout.tsx", 'usePathParams("/boards/[id]")', True),
        ("flows/[id]/n/[node]/layout.tsx", 'dynamicSegment("/flows/[id]/n/[node]")', True),
        ("(console)/keys/[id]/page.tsx", 'usePathParams("/key/[id]")', False),
        ("(console)/keys/page.tsx", 'usePathParams("/keys/[id]")', False),
        ("flows/[id]/n/[node]/layout.tsx", 'dynamicSegment("/flows/[id]")', False),
        ("a/[id]/page.tsx", 'import { useParams, useRouter } from "next/navigation";', False),
        ("a/page.tsx", 'import { useRouter } from "next/navigation";', True),
    ],
)
def test_ids_come_from_the_real_address(file: str, source: str, clean: bool) -> None:
    assert (conventions.check(f"report/web/src/app/{file}", source) == []) == clean


def test_the_repository_is_clean() -> None:
    done = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


SERVICE = "x/services/x/src/atlas_x/app.py"


@pytest.mark.parametrize(
    ("source", "why"),
    [
        ("def uuid7():\n    pass", "atlas_base"),
        ("def _uuid7():\n    pass", "atlas_base"),
        ("import logging\nlogging.basicConfig(level=1)", "日志"),
        ("def f():\n    dictConfig({})", "日志"),
        ("engine = create_async_engine(url)", "make_engine"),
        ('import os\nx = os.environ.get("A")', "Settings"),
        ('import os\nx = os.getenv("A")', "Settings"),
        ("from os import environ", "Settings"),
        ('# 就要读\nx = os.environ["A"]', "Settings"),
        ("S = Annotated[AsyncSession, Depends(get_session)]", "响应发出之后才提交"),
    ],
)
def test_services_use_the_shared_code(source: str, why: str) -> None:
    (found,) = conventions.check(SERVICE, source)
    assert why in found


@pytest.mark.parametrize(
    ("path", "source"),
    [
        (SERVICE, '# 读环境变量：别人规定的名字\nx = os.environ["A"]'),
        (SERVICE, "from atlas_base import uuid7\nx = uuid7()"),
        (SERVICE, "from os import path"),
        (SERVICE, 'S = Depends(get_session, scope="function")'),
        (SERVICE, "S = Depends(get_principal)"),
        ("infra-platform/libs/x/src/atlas_x/db.py", "create_async_engine(url)"),
        ("x/services/x/src/atlas_x/migrations/env.py", "create_async_engine(url)"),
        ("x/services/x/tests/conftest.py", 'import os\nos.environ["A"] = "1"'),
    ],
)
def test_other_places_may_write_their_own(path: str, source: str) -> None:
    assert conventions.check(path, source) == []


@pytest.mark.parametrize(
    ("path", "reported"),
    [
        ("agent-platform/services/agent/src/atlas_agent/executor/segment.py", True),
        ("agent-platform/libs/engine/src/atlas_engine/kernel/loop.py", True),
        ("agent-platform/libs/engine/src/atlas_engine/model/openai.py", False),
        ("agent-platform/services/modelgateway/src/atlas_modelgateway/app.py", False),
    ],
)
def test_protocol_names_stay_in_the_adapters(path: str, reported: bool) -> None:
    found = conventions.check(path, 'def f(m):\n    return m.protocol == "openai"\n')
    assert bool(found) is reported
    assert all("只写在适配器里" in line for line in found)
