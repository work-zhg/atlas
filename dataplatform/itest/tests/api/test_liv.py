from __future__ import annotations

import pytest
from conftest import PROXY, USAGE, Pipe


@pytest.mark.case("LIV-A01")
def test_liv_a01(pipe: Pipe) -> None:
    done = next(b["batch_uuid"] for b in pipe.batches("live") if b["status"] == "done")
    run = pipe.runs(done)[USAGE]["run_uuid"]
    kept = "SELECT attempt_no FROM dp_run WHERE run_uuid = %(r)s"
    (before,) = pipe.rows(kept, r=run)
    body = {"with_downstream": True}
    assert pipe.ops.refusal("POST", f"{PROXY}/runs/{run}/rerun", body) == (409, "RUN_LIVE")
    assert pipe.rows(kept, r=run) == [before]
