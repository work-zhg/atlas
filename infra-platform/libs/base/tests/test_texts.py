from __future__ import annotations

import copy
import json
import pickle
from collections.abc import Callable, Iterator

import pytest
from atlas_base import (
    SYSTEM_BUSY,
    AppError,
    RequestContext,
    Text,
    Versions,
    clipped,
    dump_all,
    dump_text,
    entering,
    heard,
    joined,
    lined,
    listed,
    load_all,
    load_text,
    localize,
    localize_all,
    said,
    speaking,
    texts,
    words,
)

BOOKS = {
    ("shop", "zh-CN"): {
        "agent.notFound": "智能体 {name} 不存在",
        "save.failed": "没能保存：{reason}",
        "file.total": "共 {count} 个文件",
        "file.open": "打开",
        "switch.on": "打开",
        "field.missing": "缺少：{names}",
        "only.chinese": "还没翻译 {x}",
        "odd.braces": '要是 {"a": 1} 这样，不是 {other}',
        "only.slot": "{name}",
    },
    ("shop", "en-US"): {
        "agent.notFound": "Agent {name} not found",
        "save.failed": "Not saved: {reason}",
        "file.total_one": "{count} file",
        "file.total_other": "{count} files",
        "file.open": "Open",
        "switch.on": "On",
        "field.missing": "Missing: {names}",
    },
    ("atlas_base", "zh-CN"): {"common.save": "保存"},
    ("atlas_base", "en-US"): {"common.save": "Save"},
}

t = words("shop")


@pytest.fixture(autouse=True)
def books(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(texts, "_book", lambda package, locale: BOOKS.get((package, locale), {}))
    yield


def test_a_text_is_the_chinese_sentence_until_it_leaves() -> None:
    said = t("agent.notFound", name="小助手")
    assert said == "智能体 小助手 不存在"
    assert f"日志：{said}" == "日志：智能体 小助手 不存在"
    assert localize(said) == "智能体 小助手 不存在"
    with entering(RequestContext("a" * 32, locale="en-US")):
        assert localize(said) == "Agent 小助手 not found"
    assert localize(said, "en-US") == "Agent 小助手 not found"


def test_what_is_not_translated_stays_chinese() -> None:
    assert localize(t("only.chinese", x=1), "en-US") == "还没翻译 1"
    assert localize("用户自己写的", "en-US") == "用户自己写的"


def test_an_unknown_key_is_shown_as_it_is() -> None:
    assert t("no.such") == localize(t("no.such"), "en-US") == "no.such"


def test_the_same_chinese_may_have_two_meanings() -> None:
    assert t("file.open") == t("switch.on")
    assert localize(t("file.open"), "en-US") == "Open"
    assert localize(t("switch.on"), "en-US") == "On"


def test_common_words_are_shared_by_every_package() -> None:
    assert t("common.save") == words("other")("common.save") == "保存"
    assert localize(t("common.save"), "en-US") == "Save"


def test_the_plural_follows_the_language() -> None:
    assert localize(t("file.total", count=1), "en-US") == "1 file"
    assert localize(t("file.total", count=0), "en-US") == "0 files"
    assert t("file.total", count=1) == "共 1 个文件"


def test_what_is_put_into_a_sentence_is_translated_too() -> None:
    inner = AppError("GONE", t("agent.notFound", name="A"))
    said = t("save.failed", reason=inner)
    assert said == "没能保存：智能体 A 不存在"
    assert localize(said, "en-US") == "Not saved: Agent A not found"


def test_a_template_can_be_filled_later() -> None:
    assert localize(t("file.total").fill(count=3), "en-US") == "3 files"


def test_a_list_is_joined_the_way_the_language_does() -> None:
    said = t("field.missing", names=("名称", t("file.open")))
    assert said == "缺少：名称、打开"
    assert localize(said, "en-US") == "Missing: 名称, Open"


def test_braces_that_are_not_slots_are_left_alone() -> None:
    assert t("odd.braces", name="x") == '要是 {"a": 1} 这样，不是 {other}'
    assert t("only.slot", name="{count}") == "{count}"


def test_a_saved_text_reads_back_in_any_language() -> None:
    said = t("save.failed", reason=t("agent.notFound", name="A"))
    saved = json.loads(json.dumps(dump_text(said), ensure_ascii=False))
    back = load_text(saved, "")
    assert back == said
    assert localize(back or "", "en-US") == "Not saved: Agent A not found"
    assert dump_text("模型厂商的原话") is None
    assert load_text(None, "以前的记录") == "以前的记录"


def test_texts_inside_a_saved_structure_read_back() -> None:
    report = {"hits": [t("file.open"), "scripts/run.sh"], "count": 2, "$text": "用户写的"}
    saved = json.loads(json.dumps(dump_all(report), ensure_ascii=False))
    back = load_all(saved)
    assert back == report
    assert localize_all(back, "en-US") == {**report, "hits": ["Open", "scripts/run.sh"]}


def test_an_exception_hands_its_words_on() -> None:
    assert localize(said(ValueError(t("file.open"))), "en-US") == "Open"
    assert localize(said(AppError("X", t("file.open"))), "en-US") == "Open"
    assert said(ValueError("原话")) == "原话"
    assert localize(t("save.failed", reason=ValueError(t("file.open"))), "en-US") == (
        "Not saved: Open"
    )


def test_a_saved_text_outlives_its_key() -> None:
    saved = {"package": "shop", "key": "gone", "params": {"n": 1}, "said": "老句子 1"}
    assert localize(Text.load(saved), "en-US") == "老句子 1"
    elsewhere = {**saved, "package": "not_installed_here"}
    assert localize(Text.load(elsewhere), "en-US") == "老句子 1"


@pytest.mark.parametrize(
    "clone", [copy.copy, copy.deepcopy, lambda x: pickle.loads(pickle.dumps(x))]
)
def test_a_copy_can_still_be_translated(clone: Callable[[Text], Text]) -> None:
    assert localize(clone(t("agent.notFound", name="A")), "en-US") == "Agent A not found"


def test_everything_inside_a_structure_is_translated() -> None:
    body = {"errors": [{"msg": t("file.open")}], "n": 1, "name": "打开"}
    assert localize_all(body, "en-US") == {"errors": [{"msg": "Open"}], "n": 1, "name": "打开"}


def test_the_packaged_books_are_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    assert localize(SYSTEM_BUSY) == "系统忙不过来了，请稍后再试"
    assert localize(SYSTEM_BUSY, "en-US").startswith("The system is busy")
    assert localize(words("no_such_package")("a.b"), "en-US") == "a.b"


def test_sentences_are_joined_the_way_the_language_does(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    both = joined([SYSTEM_BUSY, "x"])
    assert both == "系统忙不过来了，请稍后再试；x"
    assert localize(both, "en-US") == "The system is busy. Please try again later; x"
    assert joined([]) == ""


def test_words_written_in_several_languages_by_someone_else() -> None:
    words_of_a_rule = Versions("服务不可用", {"en-US": "Service unavailable"})
    kept = Text.load(json.loads(json.dumps(words_of_a_rule.dump())))
    said_with = t("save.failed", reason=kept)
    assert str(kept) == "服务不可用"
    assert localize(said_with, "en-US") == "Not saved: Service unavailable"
    assert localize(copy.deepcopy(kept), "en-US") == "Service unavailable"
    assert localize(kept, "ja-JP") == "服务不可用"


def test_a_translation_can_be_empty() -> None:
    assert localize(Versions("个", {"en-US": ""}), "en-US") == ""


def test_lines_and_lists_follow_the_language(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    assert lined(["a", "b", "c"]) == "a\nb\nc"
    assert (listed(["a", "b"]), localize(listed(["a", "b"]), "en-US")) == ("a，b", "a, b")


def test_data_that_looks_like_a_stored_phrase_stays_data() -> None:
    fake = {"$text": {"package": "os", "key": "a.b", "params": {}, "said": "x"}}
    body = {"args": fake, "nested": {"$text": {"$kept": 1}}, "say": t("file.open")}
    kept = load_all(json.loads(json.dumps(dump_all(body))))
    assert kept == {**body, "say": "打开"}
    assert type(kept["args"]) is dict
    assert localize(kept["say"], "en-US") == "Open"
    assert load_all({"$text": "只有一个字段的普通数据"}) == {"$text": "只有一个字段的普通数据"}


def test_long_words_are_cut_only_when_they_cannot_be_translated() -> None:
    assert clipped("abcdef", 3) == "abc"
    assert localize(clipped(t("file.open"), 1), "en-US") == "Open"


def test_words_said_while_speaking_follow_that_language() -> None:
    with speaking("en-US"):
        assert localize(t("file.open")) == "Open"
    assert localize(t("file.open")) == "打开"


def test_heard_picks_up_the_translations_that_came_along() -> None:
    answer = {"message": "没有这个目录", "translations": {"en-US": {"message": "No such folder"}}}
    message = heard(answer, "message")
    assert message == "没有这个目录"
    with speaking("en-US"):
        assert localize(message) == "No such folder"
    assert heard({"message": "旧版本只有中文"}, "message") == "旧版本只有中文"
    assert heard({}, "message") == ""
    for odd in ("x", {"en-US": "x"}, {"xx": {"message": "x"}}, {"en-US": {"message": ""}}):
        assert type(heard({"message": "a", "translations": odd}, "message")) is str
