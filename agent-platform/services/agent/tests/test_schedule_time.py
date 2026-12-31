from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atlas_agent.schedules.timing import InvalidTaskTime, TaskTime

SHANGHAI = "Asia/Shanghai"
FIVE = timedelta(minutes=5)


def when(rule: dict[str, Any], timezone: str = SHANGHAI) -> TaskTime:
    return TaskTime.model_validate({"rule": rule, "timezone": timezone})


def local(time: TaskTime, moment: datetime, count: int = 5) -> list[str]:
    from zoneinfo import ZoneInfo

    zone = ZoneInfo(time.timezone)
    return [f"{at.astimezone(zone):%m-%d %H:%M}" for at in time.upcoming(moment, count)]


def at(text: str) -> datetime:
    return datetime.fromisoformat(f"{text}+08:00").astimezone(UTC)


WORKDAYS = [1, 2, 3, 4, 5]


@pytest.mark.parametrize(
    ("rule", "now", "expected"),
    [
        pytest.param(
            {
                "kind": "interval",
                "minutes": 15,
                "start": "09:00",
                "end": "21:00",
                "weekdays": WORKDAYS,
            },
            "2026-11-16T14:37",
            ["11-16 14:45", "11-16 15:00", "11-16 15:15"],
            id="从时段开头数起，不从现在数",
        ),
        pytest.param(
            {
                "kind": "interval",
                "minutes": 15,
                "start": "09:00",
                "end": "21:00",
                "weekdays": WORKDAYS,
            },
            "2026-11-20T20:59",
            ["11-20 21:00", "11-23 09:00", "11-23 09:15"],
            id="时段结束那一刻也算，周末跳过",
        ),
        pytest.param(
            {"kind": "interval", "minutes": 50},
            "2026-11-16T23:00",
            ["11-16 23:20", "11-17 00:00", "11-17 00:50"],
            id="不限时段时每天从零点重新数",
        ),
        pytest.param(
            {"kind": "calendar", "at": ["18:00", "10:00"], "weekdays": [1, 2, 3, 4, 5, 6, 7]},
            "2026-11-16T10:00",
            ["11-16 18:00", "11-17 10:00", "11-17 18:00"],
            id="正好这一刻不算下一次",
        ),
        pytest.param(
            {"kind": "calendar", "at": ["17:00"], "weekdays": [5]},
            "2026-11-16T14:37",
            ["11-20 17:00", "11-27 17:00", "12-04 17:00"],
            id="每周五",
        ),
        pytest.param(
            {"kind": "calendar", "at": ["09:00"], "day_of_month": 1},
            "2026-11-16T14:37",
            ["12-01 09:00", "01-01 09:00", "02-01 09:00"],
            id="每月一号跨年",
        ),
        pytest.param(
            {"kind": "once", "at": "2026-11-20T10:00"},
            "2026-11-16T14:37",
            ["11-20 10:00"],
            id="只有一次",
        ),
        pytest.param(
            {"kind": "once", "at": "2026-11-16T14:37"}, "2026-11-16T14:37", [], id="过了就没有"
        ),
        pytest.param(
            {"kind": "cron", "expression": "0 */2 * * 1-5"},
            "2026-11-20T21:30",
            ["11-20 22:00", "11-23 00:00", "11-23 02:00"],
            id="Cron",
        ),
    ],
)
def test_the_next_few_times(rule: dict[str, Any], now: str, expected: list[str]) -> None:
    assert local(when(rule), at(now), 3) == expected


def test_each_task_keeps_its_own_timezone() -> None:
    nine = {"kind": "calendar", "at": ["09:00"], "weekdays": [1, 2, 3, 4, 5, 6, 7]}
    now = datetime(2026, 11, 16, 0, 0, tzinfo=UTC)
    assert when(nine).next_after(now) == datetime(2026, 11, 16, 1, 0, tzinfo=UTC)
    assert when(nine, "America/New_York").next_after(now) == datetime(
        2026, 11, 16, 14, 0, tzinfo=UTC
    )


def test_an_hour_that_does_not_exist_moves_to_the_next_real_one() -> None:
    time = when({"kind": "calendar", "at": ["02:30"], "weekdays": [7]}, "America/New_York")
    before = datetime(2026, 3, 8, 6, 0, tzinfo=UTC)
    first = time.next_after(before)
    assert first == datetime(2026, 3, 8, 7, 30, tzinfo=UTC)
    assert time.next_after(first) == datetime(2026, 3, 15, 6, 30, tzinfo=UTC)


def test_an_hour_that_happens_twice_runs_once_and_never_goes_back() -> None:
    time = when({"kind": "calendar", "at": ["01:30"], "weekdays": [7]}, "America/New_York")
    first = time.next_after(datetime(2026, 11, 1, 4, 0, tzinfo=UTC))
    assert first == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    assert time.next_after(first) == datetime(2026, 11, 8, 6, 30, tzinfo=UTC)
    between = datetime(2026, 11, 1, 6, 10, tzinfo=UTC)
    later = time.next_after(between)
    assert later is not None and later > between


@pytest.mark.parametrize(
    ("rule", "key"),
    [
        ({"kind": "interval", "minutes": 3}, "schedule.tooOften"),
        (
            {"kind": "interval", "minutes": 15, "start": "21:00", "end": "09:00"},
            "schedule.windowBackwards",
        ),
        (
            {"kind": "calendar", "at": ["10:00", "10:02"], "weekdays": [1]},
            "schedule.tooOften",
        ),
        (
            {"kind": "calendar", "at": ["00:01", "23:59"], "weekdays": [1, 2]},
            "schedule.tooOften",
        ),
        ({"kind": "calendar", "at": ["10:00"]}, "schedule.weekdaysOrDay"),
        (
            {"kind": "calendar", "at": ["10:00"], "weekdays": [1], "day_of_month": 1},
            "schedule.weekdaysOrDay",
        ),
        ({"kind": "cron", "expression": "* * * * *"}, "schedule.tooOften"),
        ({"kind": "cron", "expression": "0,59 0,23 * * *"}, "schedule.tooOften"),
        ({"kind": "cron", "expression": "0 0 9 * * *"}, "schedule.badCron"),
        ({"kind": "cron", "expression": "0 0 30 2 *"}, "schedule.badCron"),
        ({"kind": "cron", "expression": "every day at nine"}, "schedule.badCron"),
        ({"kind": "once", "at": "2026-02-30T10:00"}, "schedule.badDate"),
    ],
)
def test_times_that_are_refused(rule: dict[str, Any], key: str) -> None:
    with pytest.raises(InvalidTaskTime) as caught:
        when(rule).check(FIVE)
    assert caught.value.message.key == key  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "rule",
    [
        {"kind": "interval", "minutes": 5},
        {"kind": "calendar", "at": ["00:01", "23:59"], "weekdays": [1, 3]},
        {"kind": "calendar", "at": ["09:00"], "day_of_month": 28},
        {"kind": "once", "at": "2026-11-20T10:00"},
        {"kind": "cron", "expression": "*/5 9-18 * * 1-5"},
    ],
)
def test_times_that_are_fine(rule: dict[str, Any]) -> None:
    when(rule).check(FIVE)
