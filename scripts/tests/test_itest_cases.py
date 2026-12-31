from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import CheckConstraint, Column, Integer, MetaData, String, Table

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import itest_cases as ic

ORDERS = Table(
    "orders",
    MetaData(),
    Column("id", Integer, primary_key=True),
    Column("status", String(16)),
    CheckConstraint("status IN ('open','paid')", name="status_enum"),
    CheckConstraint("status IN ('open') OR id > 0", name="paid_has_id"),
)
FACTS = ic.Facts(
    tables={"shop": {"orders": ORDERS}},
    routes={"shop": {"/v1/orders/{}": {"GET", "DELETE"}}},
    codes=frozenset({"NAME_TAKEN"}),
)
PRODUCT: dict[str, Any] = {
    "name": "商店",
    "people": {"买家": "普通用户"},
    "environment": [{"数据库": "真的"}],
    "stop": ["内存不够"],
    "modules": [{"code": "ORD", "name": "订单", "scope": "下单"}],
}
CASE: dict[str, Any] = {
    "id": "ORD-A01",
    "title": "看订单",
    "p": "P0",
    "kind": "正向",
    "goal": "能看到自己的订单",
    "who": "买家",
    "steps": [{"GET /shop/v1/orders/{order_id}": 200}],
    "data": [{"shop.orders 这个订单": {"行数": 1, "status": "paid"}}],
}


def found(**changes: Any) -> list[str]:
    case = ic.ApiCase.model_validate({**CASE, **changes})
    return list(ic.case_problems(case, ic.Product.model_validate(PRODUCT), FACTS))


def test_a_case_that_matches_the_code_passes() -> None:
    assert found() == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"who": "路人"}, "who 里没有 product.yaml 登记的人：路人"),
        ({"round": 3}, "round: 3 要写 hold 说明为什么单独确认，别的不写"),
        ({"smoke": True, "p": "P1"}, "smoke: true 只能写在 P0、本轮就跑的用例上"),
        ({"smoke": True, "round": 2}, "smoke: true 只能写在 P0、本轮就跑的用例上"),
        ({"hold": "会影响别人"}, "round: 3 要写 hold 说明为什么单独确认，别的不写"),
        ({"steps": [{"GET /shop/v1/carts": 200}]}, "shop 没有这个接口：/v1/carts"),
        (
            {"steps": [{"PUT /shop/v1/orders/{id}": 200}]},
            "shop 的 /v1/orders/{} 不支持 PUT，只有 DELETE、GET",
        ),
        ({"steps": [{"GET /cart/v1/items": 200}]}, "网关上没有 /cart：/cart/v1/items"),
        ({"steps": [{"再建一个": "409 NAME_USED"}]}, "没有这个错误码：NAME_USED"),
        ({"data": [{"shop.orders 这个订单": {"state": "paid"}}]}, "shop.orders 没有字段 state"),
        (
            {"data": [{"shop.orders 这个订单": {"status": "done"}}]},
            "shop.orders.status 不会是 done，只有 open、paid",
        ),
        ({"data": [{"shop.orders": {"行数": 1}}]}, "shop.orders 后面要写查哪些行"),
        ({"data": [{"shop.orders 这个订单": "有"}]}, "shop.orders 要写成字段和期望的值"),
        ({"data": [{"对象存储": {"行数": 0}}]}, "对象存储 的检查写成一句话"),
    ],
)
def test_what_does_not_match_the_code_is_reported(changes: dict[str, Any], problem: str) -> None:
    assert found(**changes) == [problem]


def test_an_unknown_table_is_reported() -> None:
    [problem] = found(data=[{"shop.carts 这个人": {"行数": 0}}])
    assert problem.split("（")[0] == "没有这张表：shop.carts"


def test_values_that_describe_a_check_are_not_compared_with_the_enum() -> None:
    assert found(data=[{"shop.orders 这个订单": {"status": "和之前一样"}}]) == []


def test_calls_that_carry_their_own_key_are_not_looked_up() -> None:
    assert found(steps=[{"POST /llm/v1/messages": 401}]) == []


def test_a_status_code_can_be_written_as_a_number() -> None:
    assert ic.ApiCase.model_validate(CASE).steps == [{"GET /shop/v1/orders/{order_id}": "返回 200"}]


@pytest.fixture
def suite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ic.Suite:
    monkeypatch.setattr(ic, "ROOT", tmp_path)
    monkeypatch.setattr(ic, "facts", lambda: FACTS)
    root = tmp_path / "shop/itest"
    (root / "cases/api").mkdir(parents=True)
    dump(root / "product.yaml", PRODUCT)
    dump(root / "cases/api/ord.yaml", [CASE])
    return ic.Suite(root)


def dump(path: Path, value: Any) -> None:
    path.write_text(yaml.safe_dump(value, allow_unicode=True), encoding="utf-8")


def test_the_page_has_to_be_regenerated_after_a_change(
    suite: ic.Suite, capsys: pytest.CaptureFixture[str]
) -> None:
    assert ic.main(["check"]) == 1
    assert ic.main(["write"]) == 0
    assert ic.main(["check"]) == 0
    dump(suite.root / "cases/api/ord.yaml", [{**CASE, "title": "改了名字"}])
    capsys.readouterr()
    assert ic.main(["check"]) == 1
    assert "make itest-cases" in capsys.readouterr().out


def test_a_wrong_case_never_reaches_the_page(suite: ic.Suite) -> None:
    dump(suite.root / "cases/api/ord.yaml", [{**CASE, "who": "路人"}])
    assert ic.main(["write"]) == 1
    assert not (suite.root / "cases.html").exists()


def test_numbers_follow_the_order_in_the_file(suite: ic.Suite) -> None:
    dump(suite.root / "cases/api/ord.yaml", [CASE, {**CASE, "id": "ORD-A03"}])
    assert list(ic.problems(suite)) == ["shop/itest/cases/api/ord.yaml ORD-A03：编号应该是 ORD-A02"]


def test_every_module_is_listed_and_has_a_case(suite: ic.Suite) -> None:
    modules = [{"code": "PAY", "name": "付款", "scope": "付钱"}]
    dump(suite.root / "product.yaml", {**PRODUCT, "modules": modules})
    assert list(ic.problems(suite)) == [
        "shop/itest：模块 ord 没有写进 product.yaml",
        "shop/itest：模块 pay 一条用例都没有",
    ]


def test_a_missing_field_is_reported_with_its_name(suite: ic.Suite) -> None:
    dump(suite.root / "cases/api/ord.yaml", [{k: v for k, v in CASE.items() if k != "data"}])
    [problem] = ic.problems(suite)
    assert problem.split("：")[1].split(" ")[0] == "data"


def test_text_is_escaped_on_the_page(suite: ic.Suite) -> None:
    dump(suite.root / "cases/api/ord.yaml", [{**CASE, "title": "<script>alert(1)</script>"}])
    assert "<script>alert" not in ic.render(suite)


def test_an_unknown_product_is_refused(suite: ic.Suite) -> None:
    assert ic.main(["check", "nope"]) == 2


def test_the_cases_in_this_repository_match_the_code() -> None:
    assert ic.main(["check"]) == 0
