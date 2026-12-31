from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.api import Api
from conftest import PROXY, Pipe, yesterday

ADMIN, DUTY = "甲管理员", "平台值班员"


@pytest.mark.case("ISO-A02")
def test_iso_a02(companies: Any, api_as: Callable[..., Api], pipe: Pipe) -> None:
    (now,) = pipe.rows("SELECT now() AS at")
    duty = api_as(companies["platform"], DUTY)
    batch = pipe.batch(yesterday())
    run = next(iter(pipe.runs(batch).values()))["run_uuid"]
    task = pipe.ops.get(f"{PROXY}/tables")["data"][0]["code"]
    day = f"{yesterday()}"
    refill = {"tasks": [task], "date_from": day, "date_to": day, "reason": "集成测试：不会执行"}
    refused = (403, "MODULE_FORBIDDEN")
    assert duty.refusal("POST", f"{PROXY}/backfills", refill) == refused
    again = {"with_downstream": False}
    assert duty.refusal("POST", f"{PROXY}/runs/{run}/rerun", again) == refused
    outsider = api_as(companies["jia"], ADMIN)
    assert outsider.refusal("GET", f"{PROXY}/batches") == (403, "NOT_OPERATOR")
    assert pipe.ops.refusal("DELETE", f"{PROXY}/batches/{batch}") == (403, "NOT_ALLOWED")
    added = pipe.rows("SELECT 1 FROM dp_backfill WHERE created_at >= %(t)s", t=now["at"])
    assert added == []
