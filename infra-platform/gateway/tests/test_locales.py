from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from gw_harness import LANGFUSE, Gateway

GATEWAY = Path(__file__).resolve().parents[1] / "src" / "atlas_gateway"


def _passed(gw: Gateway, **headers: str) -> str:
    return gw.get("/atlas-ui/threads", headers=headers).json()["headers"]["accept-language"]


@pytest.fixture
def both(fresh: Gateway) -> Gateway:
    fresh.publish(fresh.key)
    fresh.services.locales = ["zh-CN", "en-US"]
    fresh.start()
    return fresh


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({}, "zh-CN"),
        ({"Cookie": "uc_locale=en-US"}, "en-US"),
        ({"Cookie": "uc_locale=zh-CN", "Accept-Language": "en-US"}, "zh-CN"),
        ({"Cookie": "uc_locale=fr-FR", "Accept-Language": "en-US"}, "zh-CN"),
        ({"Accept-Language": "en-GB,en;q=0.9"}, "en-US"),
        ({"Accept-Language": "fr-FR,fr;q=0.9,en;q=0.5,zh;q=0.2"}, "en-US"),
        ({"Accept-Language": "en;q=0.3, zh-TW;q=0.8"}, "zh-CN"),
        ({"Accept-Language": "en;q=0, zh"}, "zh-CN"),
        ({"Accept-Language": "fr-FR,fr;q=0.9"}, "en-US"),
        ({"Accept-Language": "*"}, "zh-CN"),
        ({"Accept-Language": ";;,,q=x"}, "zh-CN"),
    ],
)
def test_the_chosen_language_reaches_the_service(
    both: Gateway, headers: dict[str, str], expected: str
) -> None:
    assert _passed(both, **headers) == expected


def test_a_language_not_opened_is_chinese(gw: Gateway) -> None:
    assert _passed(gw, Cookie="uc_locale=en-US") == "zh-CN"
    assert _passed(gw, **{"Accept-Language": "fr-FR"}) == "zh-CN"
    gw.services.locales = ["zh-CN", "en-US"]
    gw.advance(5)
    assert _passed(gw, Cookie="uc_locale=en-US") == "en-US"
    gw.services.locales = ["zh-CN"]
    gw.advance(60)
    assert _passed(gw, Cookie="uc_locale=en-US") == "zh-CN"


def test_the_last_list_stays_when_usercenter_is_down(both: Gateway) -> None:
    both.services.locales = None
    both.advance(60)
    assert _passed(both, Cookie="uc_locale=en-US") == "en-US"
    both.services.locales = []
    both.advance(5)
    assert _passed(both, Cookie="uc_locale=en-US") == "en-US"


def test_sites_with_their_own_login_keep_the_browser_header(both: Gateway) -> None:
    r = both.get("/", host=LANGFUSE, headers={"Accept-Language": "fr-FR"})
    assert r.json()["headers"]["accept-language"] == "fr-FR"


def test_gateway_errors_speak_the_language(both: Gateway) -> None:
    english = {"Cookie": "uc_locale=en-US"}
    assert both.get("/atlas/v1/agents").json()["message"] == "请先登录"
    assert both.get("/atlas/v1/agents", headers=english).json()["message"] == "Please sign in"
    assert both.get("/nowhere", headers=english).json()["message"] == "This address doesn't exist"
    assert both.get("/nowhere").json()["message"] == "没有这个地址"
    bad = both.get("/atlas/v1/a%5cb", headers=english).json()
    assert (bad["code"], bad["message"]) == ("INVALID_PATH", "The request path is invalid")
    large = both.post("/uc/api/v1/auth/login", headers=english, content_length=30 * 1024 * 1024)
    assert (large.status, large.json()["message"]) == (413, "The upload is too large")


def test_blocked_login_says_how_long_in_the_language(both: Gateway) -> None:
    body = json.dumps({"account": "mei", "password": "bad"}).encode()
    for _ in range(2):
        both.post("/uc/api/v1/auth/login", body)
    said = both.post("/uc/api/v1/auth/login", body, headers={"Accept-Language": "en"}).json()
    assert said["code"] == "LOGIN_BLOCKED"
    assert said["message"] == "Too many failed sign-ins for this account. Try again in about 2 min."
    assert "约 2 分钟后再试" in both.post("/uc/api/v1/auth/login", body).json()["message"]


def test_every_key_has_words_in_every_language() -> None:
    coded = re.compile(r'(?:"[A-Z][A-Z_]+"|code), "([a-z]\w*\.\w+)"')
    sources = [*(GATEWAY / "lua").rglob("*.lua"), GATEWAY / "render.py"]
    used = {key for p in sources for key in coded.findall(p.read_text(encoding="utf-8"))}
    chinese, english = (
        json.loads((GATEWAY / "locales" / f"{locale}.json").read_text(encoding="utf-8"))
        for locale in ("zh-CN", "en-US")
    )
    assert used == set(chinese) == set(english)
    assert all(re.findall(r"{\w+}", chinese[k]) == re.findall(r"{\w+}", english[k]) for k in used)
