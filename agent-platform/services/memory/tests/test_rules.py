"""记忆服务的规则：不连库，只看给进来的条目、主题和修订。"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from atlas_memory.content.latest_wins import LatestWins
from atlas_memory.content.supersession import Forgotten, SupersessionChain
from atlas_memory.content.values import SplitGroup, SplitPlan
from atlas_memory.db.models import Entry, Revision, Topic
from atlas_memory.errors import Conflict, Invalid, VersionMismatch
from atlas_memory.revision.policies import Erasure, HomeTopic, UndoGuard


@pytest.fixture(autouse=True)
def _clean_tables() -> None:
    """盖掉 conftest 里清库的夹具：这里不连库。"""


def at(hour: int) -> datetime:
    return datetime(2026, 12, 1, hour, tzinfo=UTC)


def entry(number: int, hour: int = 9, **kw: object) -> Entry:
    return Entry(number=number, occurred_at=at(hour), **{"status": "active", **kw})


def topic(code: str, status: str = "active", **kw: object) -> Topic:
    return Topic(uuid=uuid4(), code=code, status=status, created_at=at(9), updated_at=at(9), **kw)


def test_later_write_wins_and_same_time_goes_to_the_later_arrival() -> None:
    v = LatestWins.judge(at(10), {1: entry(1, 9), 2: entry(5, 10), 3: Forgotten(at(10))})
    assert (sorted(v.heads), v.skipped, v.conflicts) == ([1, 5], [3], [])


def test_older_write_conflicts_with_a_newer_entry_or_forget() -> None:
    v = LatestWins.judge(at(8), {1: entry(4, 9), 2: Forgotten(at(9))})
    assert [(c["number"], c["current"]) for c in v.conflicts] == [(1, 4), (2, None)]


def test_chain_follows_successors_and_survives_a_cycle() -> None:
    old = entry(1, status="deleted", superseded_by=2)
    new = entry(2)
    assert SupersessionChain.follow(old, {1: old, 2: new}) is new
    a = entry(1, status="deleted", superseded_by=2, retired_at=at(7))
    b = entry(2, status="deleted", superseded_by=1, retired_at=at(8))
    assert SupersessionChain.follow(a, {1: a, 2: b}) == Forgotten(at(8))


def test_split_plan_rejects_stale_version_taken_code_and_partial_coverage() -> None:
    t = topic("偏好", version=3)
    good = SplitPlan(3, [SplitGroup("甲", "", [1]), SplitGroup("偏好", "", [2])])
    good.check(t, [1, 2], set())
    with pytest.raises(VersionMismatch):
        SplitPlan(2, good.groups).check(t, [1, 2], set())
    with pytest.raises(Conflict):
        good.check(t, [1, 2], {"甲"})
    with pytest.raises(Invalid) as e:
        good.check(t, [1, 2, 3], set())
    assert (e.value.code, e.value.context["missing"]) == ("SPLIT_COVERAGE", [3])


def test_undo_only_while_the_write_is_still_the_current_state() -> None:
    rev = Revision(uuid=uuid4(), kind="write")
    added = entry(2, created_rev_uuid=rev.uuid)
    removed = entry(1, status="deleted", retired_rev_uuid=rev.uuid)
    assert UndoGuard.stale(rev, [added], [removed]) == []
    added.retire(uuid4(), at(12), 3)
    removed.retired_rev_uuid = uuid4()
    assert UndoGuard.stale(rev, [added], [removed]) == [2, 1]


def test_restored_entry_goes_to_origin_then_hint_then_split_child() -> None:
    child = topic("甲")
    gone = topic("偏好", "split", split_into=["甲", "乙"])
    hint = topic("别处")
    lost = topic("没了", "deleted")
    homes = HomeTopic([gone, child, hint, lost])

    def pick(origin: Topic, hinted: UUID | None = None) -> str:
        return homes.pick(entry(1, topic_uuid=origin.uuid), hinted).code

    assert (pick(child), pick(gone, hint.uuid), pick(gone)) == ("甲", "别处", "甲")
    with pytest.raises(Conflict) as e:
        pick(lost)
    assert e.value.code == "TOPIC_REQUIRED"


def test_erasure_drops_empty_revisions_and_result_copies() -> None:
    empty = Revision(kind="write", removed=[1], added=[2], result={"added": "原文"})
    partly = Revision(kind="write", removed=[1], added=[3], result={"added": "原文"})
    move = Revision(kind="move", removed=[], added=[], detail={"entries": [1, 3]})
    assert Erasure.scrub([empty, partly, move], {1, 2}) == [empty]
    assert (partly.removed, partly.added, partly.result) == ([], [3], None)
    assert move.detail == {"entries": [3]}
