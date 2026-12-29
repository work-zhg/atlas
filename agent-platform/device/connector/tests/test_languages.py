from __future__ import annotations

import json
import re
import tempfile
import tomllib
from collections.abc import Iterator
from importlib import resources
from pathlib import Path

import pytest
from atlas_base.context import speaking
from atlas_connect.cli import main
from atlas_connect.config import LocalPolicy, default_toml
from atlas_connect.i18n import computer_locale, told
from atlas_connect.session import ProjectDir, Rejected

NAMES = ("LC_ALL", "LC_MESSAGES", "LANG")
SLOT = re.compile(r"{\w+}")


@pytest.fixture
def home() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="cn-") as tmp:
        yield Path(tmp)


@pytest.fixture
def computer(monkeypatch: pytest.MonkeyPatch, home: Path) -> pytest.MonkeyPatch:
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ATLAS_CONNECT_HOME", str(home / ".atlas"))
    return monkeypatch


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, "zh-CN"),
        ({"LANG": "C.UTF-8"}, "zh-CN"),
        ({"LANG": "POSIX"}, "zh-CN"),
        ({"LANG": "zh_CN.UTF-8"}, "zh-CN"),
        ({"LANG": "zh_TW.UTF-8"}, "zh-CN"),
        ({"LANG": "en_GB.UTF-8"}, "en-US"),
        ({"LANG": "de_DE.UTF-8@euro"}, "en-US"),
        ({"LANG": "zh_CN.UTF-8", "LC_MESSAGES": "en_US.UTF-8"}, "en-US"),
        ({"LANG": "en_US.UTF-8", "LC_ALL": "zh_CN.UTF-8"}, "zh-CN"),
    ],
)
def test_follows_the_computer(
    computer: pytest.MonkeyPatch, env: dict[str, str], expected: str
) -> None:
    for name, value in env.items():
        computer.setenv(name, value)
    assert computer_locale() == expected


def test_commands_speak_the_language_of_the_computer(
    computer: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["status"]) == 1
    assert capsys.readouterr().out == "连接器没在运行（atlas-connect run）\n"
    computer.setenv("LANG", "en_US.UTF-8")
    assert main(["status"]) == 1
    assert capsys.readouterr().out == "The connector isn't running (atlas-connect run)\n"
    assert main(["pair"]) == 2
    assert "Enter the platform address" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "end a session" in capsys.readouterr().out


def test_the_first_policy_is_written_in_the_language_of_the_computer(
    computer: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], home: Path
) -> None:
    computer.setenv("LANG", "en_US.UTF-8")
    assert main(["config"]) == 0
    assert "How many sessions can run at the same time" in capsys.readouterr().out
    english = (home / ".atlas" / "connect.toml").read_text(encoding="utf-8")
    assert not re.search("[一-鿿]", english)
    assert tomllib.loads(english) == tomllib.loads(default_toml())


def test_the_platform_gets_both_languages(tmp_path: Path) -> None:
    policy = LocalPolicy(allowed_roots=("~/a", "~/b"))
    with speaking("en-US"), pytest.raises(Rejected) as refused:
        ProjectDir.resolve(str(tmp_path), policy, create=False)
    answer = json.loads(json.dumps(told(refused.value.message)))
    assert answer["message"].startswith(f"目录 {tmp_path} 不在这台电脑允许的范围内（~/a、~/b）")
    assert "(~/a, ~/b)" in answer["translations"]["en-US"]["message"]


def test_every_key_has_words_in_every_language() -> None:
    root = resources.files("atlas_connect")
    chinese, english = (
        json.loads((root / "locales" / f"{locale}.json").read_text(encoding="utf-8"))
        for locale in ("zh-CN", "en-US")
    )
    assert set(chinese) == set(english)
    assert all(
        sorted(SLOT.findall(chinese[k])) == sorted(SLOT.findall(english[k])) for k in chinese
    )
