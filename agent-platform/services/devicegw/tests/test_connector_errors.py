"""连接器回的错误翻成平台的统一格式。"""

from __future__ import annotations

import json
from typing import Any

import pytest
from atlas_devicegw.relay import _refused


@pytest.mark.parametrize(
    ("answer", "message", "details"),
    [
        (
            {"error": {"kind": "not_found", "message": "没有这个目录"}},
            "没有这个目录",
            {"kind": "not_found"},
        ),
        # 没按约定回的：不能让平台这边跟着出错
        ({"error": "boom"}, "电脑没有说明原因", {}),
        ({}, "电脑没有说明原因", {}),
        (None, "电脑没有说明原因", {}),
    ],
)
def test_connector_errors_become_the_platform_format(
    answer: Any, message: str, details: dict[str, Any]
) -> None:
    response = _refused(404, answer)
    body = json.loads(response.body)
    assert response.status_code == 404
    assert (body["code"], body["message"]) == ("DEVICE_REFUSED", message)
    assert body["details"] == details
