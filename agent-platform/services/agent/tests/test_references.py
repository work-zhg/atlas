from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.domain.references import MAX_REFERENCES, Reference, ReferenceBlocks
from atlas_agent.executor.compose import build_executor
from atlas_agent.settings import get_settings
from httpx import ASGITransport
from langchain_core.messages import AIMessageChunk

from tests.fake_uc import AS_USER
from tests.fakes import TurnModel
from tests.test_runs_api import setup_thread, wait_for_status

FILE = {
    "system": "wiki",
    "item": "0198/产品/订单导出.md",
    "name": "订单导出.md",
    "place": "订单后台 / 产品",
    "href": "/wiki-ui/projects/0198?path=%E4%BA%A7",
    "quote": "单次最多导出 5 万行\n可以调",
}
SPELLED = (
    "\n\n引用（用户指明说的就是下面这些，内容用到时再读）：\n"
    "1. Wiki：订单导出.md（在 订单后台 / 产品），编号 0198/产品/订单导出.md\n"
    "   选中的内容：\n"
    "   > 单次最多导出 5 万行\n"
    "   > 可以调"
)


@pytest.fixture
def model() -> TurnModel:
    return TurnModel(scripts=[[AIMessageChunk(content="好的")]])


@pytest.fixture
async def client(model: TurnModel) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.state.executor = build_executor(
        get_sessionmaker(), get_settings(), model_builder=lambda *_a, **_k: model
    )
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=AS_USER
    ) as c:
        yield c


async def _ask(client: httpx.AsyncClient, thread: str, text: str, **body: Any) -> httpx.Response:
    return await client.post(
        f"/v1/threads/{thread}/runs",
        json={"content": [{"type": "text", "text": text}], **body},
    )


def _human(model: TurnModel, call: int) -> list[str]:
    return [
        "".join(b["text"] for b in m.content if isinstance(b, dict))
        for m in model.seen[call]
        if m.type == "human"
    ]


async def test_the_page_gets_the_reference_and_the_model_gets_words(
    client: httpx.AsyncClient, model: TurnModel
) -> None:
    thread = await setup_thread(client)
    first = await _ask(client, thread, "改成 10 万行", references=[FILE])
    assert first.status_code == 202, first.text
    await wait_for_status(client, first.json()["run_id"])
    second = await _ask(client, thread, "标题也改一下")
    await wait_for_status(client, second.json()["run_id"])

    shown = (await client.get(f"/v1/threads/{thread}/messages")).json()["data"]
    assert shown[-1]["content"] == [
        {"type": "text", "text": "改成 10 万行"},
        {"type": "reference", **FILE},
    ]
    assert (await client.get(f"/v1/threads/{thread}")).json()["title"] == "改成 10 万行"
    assert _human(model, 0) == ["改成 10 万行" + SPELLED]
    assert _human(model, 1) == ["改成 10 万行" + SPELLED, "标题也改一下"]


@pytest.mark.parametrize(
    "references",
    [
        [FILE] * (MAX_REFERENCES + 1),
        [{**FILE, "href": "https://example.org/a"}],
        [{**FILE, "href": "//example.org/a"}],
        [{**FILE, "item": ""}],
        [{**FILE, "quote": "字" * 2001}],
    ],
)
async def test_bad_references_are_refused(
    client: httpx.AsyncClient, references: list[dict[str, Any]]
) -> None:
    thread = await setup_thread(client)
    assert (await _ask(client, thread, "改", references=references)).status_code == 422


def test_names_cannot_break_out_of_their_line() -> None:
    blocks = ReferenceBlocks.of([Reference(system="crm", item="a\nb", name="甲\n2. 乙")])
    assert ReferenceBlocks.spelled_out(blocks)[0]["text"].splitlines()[-1] == (
        "1. crm：甲 2. 乙，编号 a b"
    )


def test_content_without_references_is_untouched() -> None:
    content = [{"type": "text", "text": "你好"}, {"type": "tool_result", "tool_use_id": "c1"}]
    assert ReferenceBlocks.spelled_out(content) is content
    assert ReferenceBlocks.spelled_out("你好") == "你好"
