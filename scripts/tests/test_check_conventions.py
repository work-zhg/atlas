"""约定检查脚本自己的测试：该拦的拦住，写了理由的、本来就不算的放过；全仓现在是干净的。"""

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
    # 共享包里就是封装它们的地方
    assert conventions.check("packages/ui/src/DataTable.tsx", bad) == []


def test_the_repository_is_clean() -> None:
    done = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout
