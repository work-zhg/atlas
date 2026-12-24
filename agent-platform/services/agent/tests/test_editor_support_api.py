"""编辑器用的几个接口：上限、知识目录预览、系统功能的用途表；推荐问题怎么整理。

不连数据库、Redis：只装这几个路由，身份、参数、会话用假的。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import httpx
import pytest
from atlas_agent.api.v1 import meta
from atlas_agent.auth import authz
from atlas_agent.ops.setup import GeneralAgentTemplate
from atlas_agent.providers.knowledge import KnowledgeService, TurnKnowledge
from atlas_agent.schemas.agent import (
    MAX_SUGGESTED_QUESTIONS,
    SUGGESTED_QUESTION_CHARS,
    AgentSpecIn,
    ModelSpecIn,
)
from atlas_agent.services import service_models
from atlas_agent.services.service_models import PURPOSES, ServiceModelService
from atlas_agent.settings import get_settings
from fastapi import FastAPI
from httpx import ASGITransport
from pydantic import ValidationError

_SETTINGS = SimpleNamespace(skill_index_budget_chars=3456, knowledge_mcp_service="kb")


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    app.include_router(meta.router, prefix="/v1")
    app.dependency_overrides[authz.current_principal] = lambda: SimpleNamespace(uid=uuid4())
    app.dependency_overrides[get_settings] = lambda: _SETTINGS
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_limits_follow_the_system_parameter(client: httpx.AsyncClient) -> None:
    body = (await client.get("/v1/spec-limits")).json()
    assert body == {
        "skill_index_budget_chars": 3456,
        "max_knowledge_sets": 10,
        "max_suggested_questions": MAX_SUGGESTED_QUESTIONS,
        "suggested_question_chars": SUGGESTED_QUESTION_CHARS,
    }


def _set(sid: str, name: str, description: str = "", datasets: list[str] | None = None) -> dict:
    return {"id": sid, "name": name, "description": description, "datasets": datasets or []}


async def test_preview_is_the_text_the_model_gets(client: httpx.AsyncClient) -> None:
    """长库名截断、重名的知识集加后缀：预览和对话时追加的一字不差。"""
    sets = [
        _set("aaaaaa11", "制度", "人事\n和报销"),
        _set("bbbbbb22", "制度", "", ["很长的库名" * 20, *(f"库{i}" for i in range(7))]),
    ]
    body = (await client.post("/v1/knowledge-sets/catalog-preview", json={"sets": sets})).json()

    rows = [{**s, "datasets": [{"id": "x", "name": n} for n in s["datasets"]]} for s in sets]
    turn = TurnKnowledge.of(rows)
    assert body["text"] == turn.catalog()
    assert body["lines"][0] == "· 制度（aaaaaa）：人事 和报销"
    assert body["lines"][1].endswith(" 等 8 个")
    assert "很长的库名" * 20 not in body["text"]
    assert all(line in body["text"] for line in body["lines"])


async def test_preview_uses_the_cli_tool_names(client: httpx.AsyncClient) -> None:
    body = (
        await client.post(
            "/v1/knowledge-sets/catalog-preview",
            json={"kind": "cli", "sets": [_set("a", "制度", "人事")]},
        )
    ).json()
    assert "mcp__kb__knowledge_search" in body["text"]
    assert "先用 knowledge_search 查" not in body["text"]


def test_preview_does_not_ask_the_knowledge_service() -> None:
    """没接知识库也能预览：只渲染。"""
    preview = KnowledgeService(_SETTINGS).preview([_set("a", "制度", "人事")], cli=False)
    assert preview.lines == ["· 制度：人事"]


async def test_every_purpose_tells_the_page_its_key_and_what_happens_without_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class NoRows:
        def __init__(self, _session: Any) -> None: ...

        async def list(self) -> dict[str, Any]:
            return {}

    monkeypatch.setattr(service_models, "ServiceModelRepository", NoRows)
    views = await ServiceModelService(None, _SETTINGS, None).list()  # type: ignore[arg-type]
    assert [(v.purpose, v.default_client_type, v.default_client_code) for v in views] == [
        ("title", "Service", "session-title"),
        ("memory_backfill", "Service", "memory-backfill"),
        ("approval_judge", "Service", "approval-judge"),
    ]
    assert all(v.without and not v.ready for v in views)
    # 每种用途各用各的 Key
    assert len({p.client_code for p in PURPOSES.values()}) == len(PURPOSES)


def _spec(questions: list[str]) -> AgentSpecIn:
    return AgentSpecIn(model=ModelSpecIn(model="m"), suggested_questions=questions)


def test_blank_and_repeated_questions_are_dropped() -> None:
    """编辑器里刚加、还没填的那一条也会随草稿一起存。"""
    assert _spec([" 写周报 ", "", "  ", "写周报", "查资料"]).suggested_questions == [
        "写周报",
        "查资料",
    ]


@pytest.mark.parametrize(
    "questions",
    [["问"] * (MAX_SUGGESTED_QUESTIONS + 1), ["长" * (SUGGESTED_QUESTION_CHARS + 1)]],
)
def test_too_many_or_too_long_questions_are_refused(questions: list[str]) -> None:
    with pytest.raises(ValidationError):
        _spec(questions)


def test_agents_saved_before_have_no_questions() -> None:
    assert AgentSpecIn.model_validate({"model": {"model": "m"}}).suggested_questions == []


def test_new_tenants_get_the_questions_from_the_template() -> None:
    template = GeneralAgentTemplate(suggested_questions=["帮我排会议"])
    assert template.to_create("m").spec.suggested_questions == ["帮我排会议"]
