from __future__ import annotations

import pytest
from atlas_itest.kit import at_once
from conftest import API, PM, Lab


@pytest.mark.case("FLW-A02")
def test_flw_a02(lab: Lab) -> None:
    made = lab.setup()
    api = lab.api(PM)
    for turn in range(3):
        flow = lab.start(made, f"同时提交{turn}")
        base = f"{API}/processes/{flow}/nodes/n1"
        begun = at_once(lambda base=base: api.refusal("POST", f"{base}/begin", {}))
        assert sorted(begun) == [(200, ""), (409, "NODE_ALREADY_STARTED")]
        lab.worked(flow, "n1")
        name = lab.node(flow, "n1")["name"]
        body = {"paths": [f"{name}/需求.md"]}
        handed = at_once(
            lambda base=base, body=body: api.refusal("POST", f"{base}/submissions", body)
        )
        assert sorted(handed) == [(201, ""), (409, "ALREADY_IN_REVIEW")]
        kicked = [r for r in lab.orders(flow) if r["node_id"] == "n1"]
        assert [r["kind"] for r in kicked] == ["kickoff"]
        assert len(lab.by_node("tf_submission", flow, "n1")) == 1
        (opened,) = lab.by_node("tf_review_round", flow, "n1")
        assert (opened["stage"], opened["status"]) == ("exit", "open")
