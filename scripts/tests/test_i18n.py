from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import i18n

CODE = "from .i18n import t\n\n"
HOME = Path("shop/src/atlas_shop/locales")


@pytest.fixture
def check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[object]:
    monkeypatch.setattr(i18n, "ROOT", tmp_path)
    (tmp_path / HOME).mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    terms = {"en-US": {"conversation": "chat"}}
    (tmp_path / "scripts/i18n-terms.json").write_text(json.dumps(terms), encoding="utf-8")

    def run(code: str, chinese: dict[str, str], english: dict[str, str]) -> list[str]:
        for locale, words in (("zh-CN", chinese), ("en-US", english)):
            text = json.dumps(words, ensure_ascii=False)
            (tmp_path / HOME / f"{locale}.json").write_text(text, encoding="utf-8")
        phrases, wrong = i18n.python_phrases(CODE + code, "shop/src/atlas_shop/a.py")
        package = i18n.Package("atlas_shop", "python", HOME, phrases, wrong)
        monkeypatch.setattr(i18n, "packages", lambda: (package,))
        return i18n.problems()

    yield run


SAVED = 'said = t("order.saved", name=name)'
ZH, EN = {"order.saved": "已保存 {name}"}, {"order.saved": "Saved {name}"}


def test_code_and_both_languages_agree(check) -> None:  # type: ignore[no-untyped-def]
    assert check(SAVED, ZH, EN) == []


@pytest.mark.parametrize(
    ("code", "chinese", "english", "told"),
    [
        (SAVED, ZH, {}, "en-US 里没有 order.saved"),
        (SAVED, {}, EN, "zh-CN 里没有 order.saved"),
        ("", ZH, EN, "没有人用：order.saved"),
        ('t("order.saved", who=1)', ZH, EN, "用到了没有给的变量：name"),
        (SAVED, ZH, {"order.saved": "Saved"}, "两种语言的变量不一样"),
        (SAVED, {"order.saved": "<a>{name}</a>"}, EN, "两种语言的标签不一样"),
        (SAVED, ZH, {"order.saved": "Conversation {name} saved"}, "用词要统一成 chat"),
        ('t("已保存")', {}, {}, "要直接写 key"),
        ("t(key)", {}, {}, "要直接写 key"),
        ('raise Conflict("TAKEN", "已经有同名的")', {}, {}, "要放进词条文件"),
    ],
)
def test_what_is_wrong_is_told(  # type: ignore[no-untyped-def]
    check, code: str, chinese: dict[str, str], english: dict[str, str], told: str
) -> None:
    assert any(told in problem for problem in check(code, chinese, english))


def test_english_may_have_two_forms(check) -> None:  # type: ignore[no-untyped-def]
    code = 't("order.kept", count=n)'
    forms = {"order.kept_one": "Kept {count} day", "order.kept_other": "Kept {count} days"}
    assert check(code, {"order.kept": "保留 {count} 天"}, forms) == []
    del forms["order.kept_one"]
    found = check(code, {"order.kept": "留 {count} 天"}, forms)
    assert any("里没有 order.kept" in problem for problem in found)


@pytest.mark.skipif(
    not (i18n.ROOT / "packages/ui/node_modules/typescript").is_dir(), reason="没装前端依赖"
)
def test_page_code_with_chinese_left_in_is_told(tmp_path: Path) -> None:
    page = tmp_path / "Page.tsx"
    page.write_text(
        'const groups = { 今天: [], "近 7 天": [] };\n'
        'const taken = () => Promise.reject(new Error("已有同名模型"));\n'
        'const lost = () => { throw new Error("缺少 <Provider>"); };\n'
        'const brackets = { "（": "(" };\n',
        encoding="utf-8",
    )
    tool = json.dumps((i18n.ROOT / "scripts/i18n_frontend.mjs").as_uri())
    where = json.dumps(os.path.relpath(page, i18n.ROOT))
    script = (
        f"import {{ parse, shown }} from {tool}; const said = [];"
        f"shown(parse({where}), (_, text) => said.push(text));"
        "console.log(JSON.stringify(said));"
    )
    command = ["node", "--input-type=module", "-e", script]
    out = subprocess.run(command, cwd=i18n.ROOT, capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == ["今天", '"近 7 天"', "已有同名模型"]
