"""页面上的条件拼成 LogsQL：人填的内容永远只是一段文字。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from atlas_logquery.search import Level, LogFilter, to_logsql

START = datetime(2026, 12, 24, 1, 0, tzinfo=UTC)
TIME = "_time:[2026-12-24T01:00:00.000Z, 2026-12-24T02:00:00.000Z]"


def logsql(**given: object) -> str:
    text = to_logsql(LogFilter(START, START + timedelta(hours=1), **given))  # type: ignore[arg-type]
    assert text.startswith(TIME)
    return text.removeprefix(TIME).strip()


def test_nothing_but_time() -> None:
    assert logsql() == ""


def test_request_id_finds_what_it_caused_too() -> None:
    assert logsql(request_id="r-1") == '(request_id:="r-1" or caused_by:="r-1")'


def test_everything_together() -> None:
    assert logsql(text="连不上", service="report", level=Level.WARNING) == (
        '(_msg:*"连不上"* or exc:*"连不上"*) service:="report" level:in("WARNING", "warn", "WARN")'
    )


def test_text_cannot_become_part_of_the_query() -> None:
    nasty = '" or * | delete\\'
    assert logsql(text=nasty) == (
        '(_msg:*"\\" or * | delete\\\\"* or exc:*"\\" or * | delete\\\\"*)'
    )
