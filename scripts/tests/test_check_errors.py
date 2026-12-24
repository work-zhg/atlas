"""错误码的检查（scripts/check_errors.py）：抛的、登记的、前端判断的要一致。"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import check_errors as ce

HOME = Path("shop/src/atlas_shop")

ERRORS = """
class ShopError(AppError):
    default_code = "INVALID"

class Conflict(ShopError):
    status_code = 409

CATALOG = ErrorCatalog({
    "INVALID": (400, "填的内容不对"),
    "NAME_TAKEN": (409, "已经有同名的"),
})
"""


def problems(*codes: str, errors: str = ERRORS) -> list[str]:
    sources = [ce.Source(HOME / "errors.py", ast.parse(errors))]
    sources += [ce.Source(HOME / f"m{i}.py", ast.parse(text)) for i, text in enumerate(codes)]
    found = ce.services(ce.error_classes(sources), sources)
    return ce.backend_problems(found, sources, {"NOT_FOUND"})


TAKEN = 'raise Conflict("NAME_TAKEN", "已经有同名的")'


@pytest.mark.parametrize(
    "code",
    [
        'raise Conflict("SOLD_OUT", "卖完了")',
        'raise Conflict("卖完了", code="SOLD_OUT")',
        'raise cls("SOLD_OUT", "卖完了")',
        'return ErrorBody.new("SOLD_OUT", "卖完了").response(409)',
        'class SoldOut(Conflict):\n    code = "SOLD_OUT"',
        'class SoldOut(Conflict):\n    def __init__(self):\n        super().__init__("SOLD_OUT")',
    ],
)
def test_a_code_that_is_not_registered(code: str) -> None:
    if code.startswith("return"):
        code = f"def answer():\n    {code}"
    (said,) = problems(TAKEN, code)
    assert said.startswith(f"{HOME}/m1.py:") and "SOLD_OUT 没有登记" in said


def test_registered_and_shared_codes_are_fine() -> None:
    assert problems(TAKEN, 'raise Conflict("NOT_FOUND", "没有")') == []


def test_a_registered_code_nobody_returns() -> None:
    (said,) = problems("x = 1")
    assert "登记了错误码 NAME_TAKEN" in said


def test_reasons_of_failed_runs_count_as_codes() -> None:
    """运行事件里小写的 kind，在请求里抛出来时换成大写。"""
    assert problems('class Taken(Exception):\n    kind = "name_taken"') == []


def test_the_frontend_only_compares_codes_that_exist() -> None:
    page = """
    if (e.code === "NAME_TAKEN") return;
    if (e.code !== "NAME_TAKN") return;
    if (out.failure.code === "BUSY") wait();
    """
    (said,) = ce.frontend_problems({Path("web/page.tsx"): page}, {"NAME_TAKEN"})
    assert said == "web/page.tsx:3：判断的错误码 NAME_TAKN 没有服务会回"


def test_this_repository_is_consistent() -> None:
    assert ce.main() == 0
