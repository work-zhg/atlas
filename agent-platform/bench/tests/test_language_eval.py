from __future__ import annotations

import pytest
from atlas_bench.agent.language import chinese_pct
from atlas_bench.agent.platforms.atlas import _run_headers
from atlas_bench.agent.tasks import load_suite
from atlas_bench.agent.trajectory import check_expectations


@pytest.mark.parametrize(
    ("said", "low", "high"),
    [
        ("The limit is 600 yuan per night.", 0, 0),
        ("上海每晚最多 600 元。", 100, 100),
        (
            "Section “住宿标准” of policy.md says the limit in Shanghai is 600 yuan per night.",
            10,
            25,
        ),
        ("按 policy.md 的“住宿标准”，西安算其他省会城市，每晚最多 450 元。", 85, 100),
        ("Done.\n```\n各位同事：本周六网络维护\n```", 0, 0),
        ("", 50, 50),
    ],
)
def test_how_much_of_a_reply_is_chinese(said: str, low: int, high: int) -> None:
    assert low <= chinese_pct(said) <= high


def test_every_task_says_which_language_to_answer_in() -> None:
    tasks = load_suite("language")
    assert len(tasks) == 5
    for task in tasks:
        good, bad = (0, 100) if "english" in task.tags else (100, 0)
        for pct, passed in ((good, True), (bad, False), (chinese_pct(""), False)):
            _, ok = check_expectations(task.expect, [], {"reply_chinese_pct": pct})
            assert ok is passed, task.id


def test_the_run_is_started_in_the_language_of_the_task() -> None:
    sent = {t.id.split("/")[1]: _run_headers(t)["Accept-Language"] for t in load_suite("language")}
    assert sent["english-question-chinese-files"] == "en-US"
    assert sent["english-question-chinese-interface"] == "zh-CN"
    assert {_run_headers(t)["Accept-Language"] for t in load_suite("demo")} == {"zh-CN"}
