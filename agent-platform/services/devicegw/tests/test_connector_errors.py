"""连接器回的错误翻成平台的统一格式。不连库、不连 Redis。"""

from __future__ import annotations

import json
from typing import Any

import pytest
from atlas_devicegw.relay import _refused


@pytest.fixture(scope="session", autouse=True)
def _database() -> None:
    """盖掉 conftest 里建测试库的：这里用不到。"""


@pytest.mark.parametrize(
    ("answer", "code", "message"),
    [
        ({"error": {"kind": "not_found", "message": "没有这个目录"}}, "NOT_FOUND", "没有这个目录"),
        # 没按约定回的：不能让平台这边跟着出错
        ({"error": "boom"}, "DEVICE_ERROR", "电脑没有说明原因"),
        ({}, "DEVICE_ERROR", "电脑没有说明原因"),
        (None, "DEVICE_ERROR", "电脑没有说明原因"),
    ],
)
def test_connector_errors_become_the_platform_format(answer: Any, code: str, message: str) -> None:
    response = _refused(404, answer)
    body = json.loads(response.body)
    assert response.status_code == 404
    assert (body["code"], body["message"], body["details"]) == (code, message, {})
