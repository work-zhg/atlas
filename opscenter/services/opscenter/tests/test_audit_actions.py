"""审计动作的登记：名字、分类、没写结果时算什么。

不连数据库：目录里建库、清表的夹具在这里换成空的。
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from atlas_opscenter.api.audit import _describe
from atlas_opscenter.audit import ACTIONS, AuditLog, Category, Outcome, Who, outcome_of
from atlas_opscenter.tenants import OperationPlanner


@pytest.fixture(scope="module", autouse=True)
def _databases() -> Iterator[None]:
    yield


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    yield


def _entry(action: str, target: str | None = None, result: str | None = None) -> Any:
    return SimpleNamespace(action=action, target=target, result=result)


def test_every_tenant_operation_and_proxied_method_is_registered() -> None:
    kinds = [c for c in OperationPlanner.plan.__code__.co_consts if isinstance(c, str)]
    for kind in (k for k in kinds if k.isupper()):
        action = ACTIONS[f"tenant.{kind.lower()}"]
        assert action.category is Category.TENANT and action.unsettled is Outcome.RUNNING
    for method in ("post", "put", "patch", "delete"):
        assert ACTIONS[f"system.{method}"].category is Category.SYSTEM
    assert ACTIONS["signup.settings"].category is Category.SIGNUP


def test_an_unregistered_action_is_refused() -> None:
    with pytest.raises(ValueError, match="没有登记"):
        AuditLog.record(MagicMock(), Who.system(), "tenant.someday")


def test_what_the_page_shows() -> None:
    registry: Any = {"modelgateway": SimpleNamespace(name="模型平台")}
    assert _describe(_entry("system.put", "modelgateway /market/models/1"), registry) == (
        "模型平台 · 修改",
        "/market/models/1",
    )
    assert _describe(_entry("system.post", "gone /x"), registry) == ("gone · 提交", "/x")
    assert _describe(_entry("signup.settings", "自助注册"), registry) == (
        "修改自助注册设置",
        "自助注册",
    )
    # 以后版本退回来时库里会有这版不认识的动作
    assert _describe(_entry("x.y", "z"), registry) == ("x.y", "z")


def test_an_operation_across_systems_is_running_until_it_is_settled() -> None:
    assert outcome_of(_entry("tenant.setup")) is Outcome.RUNNING
    assert outcome_of(_entry("tenant.setup", result="FAILED")) is Outcome.FAILED
    assert outcome_of(_entry("tenant.update")) is Outcome.OK
    assert outcome_of(_entry("login.failed")) is Outcome.FAILED
