from __future__ import annotations

from collections.abc import Callable

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button
from conftest import KMS, drawer, more
from playwright.sync_api import Page, expect

SHOWN = {"source", "path", "instance", "current", "materials", "roots", "can_rewrap"}


@pytest.mark.case("RKY-P01")
def test_rky_p01(
    ui: Callable[[str], Page], ops: Api, watch: Callable[..., PageProblems], screens: Screens
) -> None:
    page = ui("/keys")
    watch(page)
    more(page, "根密钥")
    box = drawer(page, "根密钥")
    screens.take(page, "根密钥")
    root = ops.get(f"{KMS}/root")
    assert set(root) == SHOWN
    assert all(set(r) == {"id", "current", "materials", "missing"} for r in root["roots"])
    using = next(r for r in root["roots"] if r["current"])
    line = box.locator("tbody tr.ant-table-row").filter(has_text=using["id"])
    expect(line).to_contain_text("当前使用")
    expect(line).to_contain_text(str(using["materials"]))
    expect(box).to_contain_text(root["source"])
    expect(box).to_contain_text(root["path"])
    assert not [r["id"] for r in root["roots"] if r["missing"]]
    expect(button(box, "使用当前根密钥重新加密")).to_be_disabled()
