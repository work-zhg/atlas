from __future__ import annotations

import base64
import struct
from dataclasses import replace
from typing import Any

import pytest
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.filesystem import FileData, ReadResult
from atlas_engine.contracts.model import ModelRequest
from atlas_engine.kernel.loop import End
from atlas_engine.kernel.tools.files import IMAGE_SEEN_ONCE_HINT
from harness import TRAITS, MemoryFiles, Rig, Say, Script, asks, call

PNG = base64.b64encode(
    b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 1280, 720)
).decode()
SHOT = "/shots/a.png"
ASK = {"path": SHOT, "intent": "下载年报", "question": "页面上有什么按钮？"}


class Pictures(MemoryFiles):
    async def aread(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        found = self.files.get(self.canonical(path))
        if found is None:
            return ReadResult(error=f"File '{path}' not found")
        return ReadResult(file_data=FileData(content=found, encoding="base64"), version="1")


def inspecting(*answers: Any, args: dict[str, Any] = ASK, content: str = PNG) -> Rig:
    steps = asks(call("s", "inspect_screenshot", **args))
    rig = Rig(Script(steps, Say("好")), files=Pictures({SHOT: content}), mode="manual")
    rig.caps["vision_model"] = Script(*answers)
    return rig


def names(request: ModelRequest) -> set[str]:
    return {tool.name for tool in request.tools}


async def test_the_picture_goes_to_the_other_model_and_only_words_come_back() -> None:
    rig = await inspecting(Say("概况：登录页，有「下载」按钮")).run()
    assert rig.end is End.FINISHED and not rig.gate.asked
    assert rig.results() == {"s": ("done", "概况：登录页，有「下载」按钮")}
    [asked] = rig.caps["vision_model"].requests
    assert "宽 1280、高 720 像素" in asked.system and not asked.tools
    [shown, words] = asked.entries[0].content
    assert shown["data"] == PNG and shown["media_type"] == "image/png"
    assert words["text"] == "意图：下载年报\n问题：页面上有什么按钮？"
    assert PNG not in str(rig.model.requests)
    assert "登录页" not in str(rig.of(EventType.MESSAGE_DELTA))


@pytest.mark.parametrize(
    ("args", "answers", "content", "said", "outcome"),
    [
        pytest.param({"path": SHOT, "question": "x"}, (), PNG, "intent", "not_run", id="没写意图"),
        pytest.param({**ASK, "path": "/a.txt"}, (), PNG, "不是图片", "not_run", id="不是图片"),
        pytest.param({**ASK, "path": "/b.png"}, (), PNG, "读不到截图", "failed", id="没有这张图"),
        pytest.param(ASK, (), "A" * 8_000_000, "太大", "failed", id="太大"),
        pytest.param(ASK, (RuntimeError("断了"),), PNG, "看图失败", "failed", id="模型出错"),
        pytest.param(ASK, (Say(" "),), PNG, "没有给出回答", "failed", id="空回答"),
    ],
)
async def test_what_goes_wrong_is_told_back(
    args: dict[str, Any], answers: tuple[Any, ...], content: str, said: str, outcome: str
) -> None:
    rig = await inspecting(*answers, args=args, content=content).run()
    assert rig.end is End.FINISHED
    assert rig.outcomes() == {"s": outcome} and said in rig.results()["s"][1]


async def test_it_needs_a_workspace_and_a_model_that_sees() -> None:
    for files, seeing in ((None, True), (MemoryFiles(), False)):
        rig = Rig(Script(Say("好")), files=files)
        if seeing:
            rig.caps["vision_model"] = Script()
        await rig.run()
        assert "inspect_screenshot" not in names(rig.model.requests[0])


async def test_a_picture_read_by_the_model_itself_is_there_for_one_step() -> None:
    reads = asks(call("r", "read_file", file_path=SHOT))
    search = asks(call("s", "search", prefix="/"))
    rig = Rig(Script(reads, search, Say("好")), files=Pictures({SHOT: PNG}))
    await rig.run()
    first, second = rig.model.requests[1:]
    assert PNG in str(first.entries) and IMAGE_SEEN_ONCE_HINT in str(first.entries)
    assert PNG not in str(second.entries) and IMAGE_SEEN_ONCE_HINT not in str(second.entries)
    assert SHOT in str(second.entries)


async def test_a_model_that_cannot_see_gets_the_path_instead() -> None:
    blind = Script(
        asks(call("r", "read_file", file_path=SHOT)),
        Say("好"),
        traits=replace(TRAITS, vision=False),
    )
    await Rig(blind, files=Pictures({SHOT: PNG})).run()
    seen = str(blind.requests[1].entries)
    assert PNG not in seen and IMAGE_SEEN_ONCE_HINT not in seen and SHOT in seen


async def test_pictures_from_the_user_stay() -> None:
    picture = {"type": "image", "media_type": "image/png", "data": PNG, "path": SHOT}
    rig = Rig(Script(asks(call("s", "search", prefix="/")), Say("好")), files=MemoryFiles())
    rig.journal.entries[0].content.append(picture)
    await rig.run()
    assert all(PNG in str(request.entries) for request in rig.model.requests)
