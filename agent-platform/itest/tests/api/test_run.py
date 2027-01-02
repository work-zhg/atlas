from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from atlas_itest.kit import until
from conftest import ATLAS, MEMBER, MEMBER_2, WORKER, Lab, body_text

MISSING = (404, "NOT_FOUND")


def said(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}]}


@pytest.mark.case("RUN-A06")
def test_run_a06(lab: Lab) -> None:
    agent = lab.agent("等批准", WORKER, ["filesystem"], mode="manual", readers=(MEMBER, MEMBER_2))
    thread, mine = lab.thread(MEMBER, agent), lab.api(MEMBER)
    run = lab.ask(MEMBER, thread, f"写一个文件 {lab.mark}.txt，内容是「一」，然后只回复「好了」")
    until(lambda: lab.runs(thread)[-1]["status"] == "suspended", 180, 1)
    runs, inputs = f"{ATLAS}/threads/{thread}/runs", f"{ATLAS}/threads/{thread}/inputs"

    def put_in(text: str, key: str) -> Any:
        body = {**said(text), "interject": True}
        return mine.attempt("POST", runs, json=body, headers={"Idempotency-Key": key})

    key = str(uuid4())
    first, again = put_in("要撤回的", key), put_in("要撤回的", key)
    assert (first.status_code, first.json()["status"]) == (202, "waiting")
    assert again.json()["message_id"] == first.json()["message_id"]
    (listed,) = mine.get(inputs)["data"]
    assert (listed["status"], listed["run_id"]) == ("waiting", run)
    one = f"{inputs}/{listed['id']}"

    other = lab.api(MEMBER_2)
    for method, path, body in (
        ("GET", inputs, None),
        ("PATCH", one, said("改成别的")),
        ("DELETE", one, None),
        ("POST", runs, {**said("插一句"), "interject": True}),
    ):
        assert other.refusal(method, path, body) == MISSING, f"{method} {path}"

    assert mine.patch(one, said("改过的"))["content"] == said("改过的")["content"]
    assert mine.status("DELETE", one) == 204
    assert mine.refusal("DELETE", one) == MISSING

    kept = f"{inputs}/{put_in('回复的最后再加一句：已归档', str(uuid4())).json()['message_id']}"
    (asked,) = lab.approvals(run)
    decide = f"{ATLAS}/runs/{run}/approvals/{asked['approval_uuid']}"
    mine.post(decide, {"decision": "approved"})
    assert lab.finished(MEMBER, run)["status"] == "succeeded"
    assert mine.refusal("PATCH", kept, said("来不及了"))[0] == 409
    assert mine.refusal("DELETE", kept)[0] == 409
    assert lab.pending(thread) == []
    assert len(lab.runs(thread)) == 1
    words = [body_text(m) for m in lab.messages(thread) if m["role"] == "user"]
    assert len(words) == 2 and "已归档" in words[1]
