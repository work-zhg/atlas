from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button, row, row_action, toast
from atlas_itest.config import Config
from atlas_itest.kit import until
from conftest import AUDITOR, DATABASE, KMS, SECRET, TestKey, drawer, more, opened_text
from playwright.sync_api import Page, expect

PERIOD = "key.rotation_days"
FRESH = "itest"
ROOTS = Path(__file__).parents[1] / "roots.py"
STORED = ("mcp-gateway", "model-gateway")
USED_S = 900
SPREAD_S = 60
SHOWN = {"source", "path", "instance", "current", "materials", "roots", "can_rewrap"}


@pytest.mark.case("RKY-P01")
def test_rky_p01(
    ui_as: Callable[[str, str], Page],
    ops: Api,
    watch: Callable[..., PageProblems],
    screens: Screens,
) -> None:
    page = ui_as(AUDITOR, "/keys")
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
    again = button(box, "使用当前根密钥重新加密")
    expect(again).to_be_disabled()
    expect(again).to_have_attribute("title", "需要 Owner 权限")


def roots(config: Config, action: str, target: str) -> None:
    command = [config.server_shell, f"python3 -I - {action} {target}"]
    done = subprocess.run(command, input=ROOTS.read_text(), capture_output=True, text=True)
    print(action, target, done.stdout.strip().replace("\n", "；"))
    assert done.returncode == 0, done.stderr[-600:]


@pytest.mark.case("RKY-P02")
def test_rky_p02(
    key: TestKey,
    config: Config,
    ui: Callable[[str], Page],
    watch: Callable[..., PageProblems],
    screens: Screens,
) -> None:
    ops, db = key.ops, key.db
    (kept,) = ops.get(f"{KMS}/root")["roots"]
    old, total = kept["id"], kept["materials"]
    versions = "SELECT key_uuid::text, version, root_id FROM kms_key_material ORDER BY 1, 2"
    before = db.rows(DATABASE, versions)
    assert {r["root_id"] for r in before} == {old}
    sealed = key.encrypt().body["ciphertext"]
    roots(config, "keep", f"/root/backup-rky-p02-{key.began:%Y%m%d%H%M%S}")

    def decrypted(since: datetime) -> dict[str, dict[str, int]]:
        listed = db.rows(
            DATABASE,
            "SELECT caller_code, outcome, count(*) AS n FROM kms_audit_event"
            " WHERE action = 'decrypt' AND created_at >= %(t)s GROUP BY 1, 2",
            t=since,
        )
        found: dict[str, dict[str, int]] = {}
        for r in listed:
            found.setdefault(r["caller_code"], {})[r["outcome"]] = r["n"]
        return found

    def now() -> datetime:
        return db.rows(DATABASE, "SELECT now() AS at")[0]["at"]

    try:
        roots(config, "add", FRESH)
        page = ui("/keys")
        watch(page)
        more(page, "根密钥")
        box = drawer(page, "根密钥")
        lines = box.locator("tbody tr.ant-table-row")
        fresh, stale = lines.filter(has_text=FRESH), lines.filter(has_text=old)
        expect(fresh).to_contain_text("当前使用")
        expect(stale).to_contain_text("待更换")
        expect(stale).to_contain_text(str(total))
        expect(box).to_contain_text(f"{total} 个密钥版本仍由旧根密钥加密")
        screens.take(page, "新的当前使用，旧的待更换")
        assert opened_text(key.decrypt(sealed)) == SECRET
        button(box, "使用当前根密钥重新加密").click()
        toast(page, f"已重新加密 {total} 个密钥版本")
        expect(stale).to_contain_text("可移除")
        expect(fresh).to_contain_text(str(total))
        screens.take(page, "旧的可移除")
        swapped = now()
        assert opened_text(key.decrypt(sealed)) == SECRET
        after = db.rows(DATABASE, versions)
        assert after == [{**r, "root_id": FRESH} for r in before]
        (done,) = db.rows(
            DATABASE,
            "SELECT params FROM kms_audit_event"
            " WHERE action = 'root_rewrap' AND created_at >= %(t)s",
            t=key.began,
        )
        assert done["params"] == {"to": FRESH, "count": total}
        print("现在去跑一条带凭据的智能体用例")
        until(lambda: all(decrypted(swapped).get(a, {}).get("ok") for a in STORED), USED_S, 5)
        print("换完以后各应用的解密：", decrypted(swapped))
    finally:
        roots(config, "first", old)
        back = ops.post(f"{KMS}/root/rewrap")
        print("换回来：", back)
        roots(config, "drop", FRESH)
    assert [(r["id"], r["materials"]) for r in ops.get(f"{KMS}/root")["roots"]] == [(old, total)]
    assert db.rows(DATABASE, versions) == before
    assert opened_text(key.decrypt(sealed)) == SECRET
    refused = {a: o for a, o in decrypted(key.began).items() if set(o) != {"ok"}}
    assert refused == {}


def rotations(ops: Api) -> dict[str, datetime]:
    listed = ops.get(f"{KMS}/keys")["items"]
    return {
        k["code"]: datetime.fromisoformat(k["next_rotation"]) for k in listed if k["next_rotation"]
    }


def spread(ops: Api, wanted: dict[str, datetime]) -> bool:
    return all(rotations(ops) == wanted for _ in range(6))


@pytest.mark.case("RKY-P03")
def test_rky_p03(
    key: TestKey,
    editor: str,
    ui: Callable[[str], Page],
    ui_as: Callable[[str, str], Page],
    api_as: Callable[..., Api],
    companies,
    watch: Callable[..., PageProblems],
    screens: Screens,
) -> None:
    ops = key.ops
    path = f"{KMS}/configs/{PERIOD}"
    kept, before = ops.get(path), rotations(ops)
    print("原值：", kept["effective"], "改过没有：", kept["overridden"])
    body = {"value": kept["effective"], "expected_version": kept["version"], "note": "不该成功"}
    refused = api_as(companies["platform"], editor).refusal("PUT", path, body)
    assert refused == (403, "KEY_LEVEL_FORBIDDEN")
    page = ui_as(editor, "/keys")
    watch(page, r"/configs 返回 403")
    more(page, "参数设置")
    box = drawer(page, "参数设置")
    screens.take(page, "编辑员打开参数设置")
    denied = box.locator("[role=alert]").filter(has_text=re.compile("权限"))
    edits = [b.is_enabled() for b in box.get_by_role("button", name="编辑").all()]
    print("编辑员看到：", denied.all_inner_texts(), "能点的编辑：", sum(edits))
    assert denied.count() or (edits and not any(edits))
    page = ui("/keys")
    watch(page)
    more(page, "参数设置")
    box = drawer(page, "参数设置")
    line = row(box, PERIOD)

    def change(value: int) -> None:
        button(line, "编辑").click()
        editing = page.locator(".ant-drawer-open").last
        editing.locator(".ant-drawer-body input").first.fill(str(value))
        button(editing, "保存").click()
        toast(page, "已保存")

    try:
        change(kept["effective"] + 1)
        expect(line).to_contain_text(str(kept["effective"] + 1))
        row_action(page, line, "修改记录")
        past = page.locator(".ant-drawer-open").last
        expect(past.locator("tbody tr.ant-table-row").first).to_contain_text("当前")
        screens.take(page, "修改记录")
        later = {code: at + timedelta(days=1) for code, at in before.items()}
        print(f"改完 {until(lambda: spread(ops, later), SPREAD_S, 0.5):.1f} 秒后各副本都按新的算")
        page.reload()
        shown = row(page, key.code)
        expect(shown).to_contain_text(f"{later[key.code] + timedelta(hours=8):%Y-%m-%d}")
        screens.take(page, "下次轮换晚了一天")
    finally:
        now = ops.get(path)
        if now["effective"] != kept["effective"]:
            value = kept["value"] if kept["overridden"] else None
            back = {"value": value, "expected_version": now["version"], "note": "集成测试改回"}
            ops.put(path, back)
    assert ops.get(path)["effective"] == kept["effective"]
    print(f"改回 {until(lambda: spread(ops, before), SPREAD_S, 0.5):.1f} 秒后各副本都按原来的算")
    page.reload()
    expect(row(page, key.code)).to_contain_text(f"{before[key.code] + timedelta(hours=8):%Y-%m-%d}")
    screens.take(page, "改回以后")
