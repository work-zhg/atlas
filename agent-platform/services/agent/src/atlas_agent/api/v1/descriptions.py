from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from ...auth.authz import PrincipalDep
from ...deps import SessionDep, SettingsDep
from ...descriptions import DescriptionService, DescriptionSources
from ...schemas.description import (
    DescriptionOut,
    QuestionsIn,
    ServiceDescriptionsOut,
    WeakDescriptionsOut,
    description_out,
    service_out,
    weak_out,
)

router = APIRouter(prefix="/descriptions", tags=["descriptions"])


async def _sources(settings: SettingsDep, principal: PrincipalDep) -> DescriptionSources:
    return DescriptionSources(settings, principal.uid)


async def _service(
    request: Request,
    session: SessionDep,
    sources: Annotated[DescriptionSources, Depends(_sources)],
) -> DescriptionService:
    return DescriptionService(session, sources, request.app.state.descriptions)


DescriptionsDep = Annotated[DescriptionService, Depends(_service)]


@router.get("/weak", response_model=WeakDescriptionsOut)
async def weak_descriptions(descriptions: DescriptionsDep) -> WeakDescriptionsOut:
    """哪些技能、哪些服务的描述该改。列表页用，只看测过的，不会开始测试。"""
    return weak_out(await descriptions.weak())


@router.post("/skills/{slug}", response_model=DescriptionOut)
async def test_skill_description(slug: str, descriptions: DescriptionsDep) -> DescriptionOut:
    """打开页面、上传或者改了描述以后调。测过的直接给结果，没有测过的排上，在后台做。"""
    return description_out(await descriptions.skill(slug, test=True))


@router.get("/skills/{slug}", response_model=DescriptionOut)
async def get_skill_description(slug: str, descriptions: DescriptionsDep) -> DescriptionOut:
    """本人有草稿时是草稿的描述，否则是正在使用的版本的。能修改这个技能的人才能看。"""
    return description_out(await descriptions.skill(slug, test=False))


@router.post("/services/{name}", response_model=ServiceDescriptionsOut)
async def test_service_descriptions(
    name: str, descriptions: DescriptionsDep
) -> ServiceDescriptionsOut:
    """已启用的工具和服务说明。没有测过、改过描述的才测。"""
    return service_out(await descriptions.service(name, test=True))


@router.get("/services/{name}", response_model=ServiceDescriptionsOut)
async def get_service_descriptions(
    name: str, descriptions: DescriptionsDep
) -> ServiceDescriptionsOut:
    """不带测试问题；看某一个工具的用它的 id 取。"""
    return service_out(await descriptions.service(name, test=False))


@router.get("/{description_id}", response_model=DescriptionOut)
async def get_description(description_id: UUID, descriptions: DescriptionsDep) -> DescriptionOut:
    return description_out(await descriptions.one(description_id))


@router.put("/{description_id}/questions", response_model=DescriptionOut)
async def edit_description_questions(
    description_id: UUID, body: QuestionsIn, descriptions: DescriptionsDep
) -> DescriptionOut:
    """改「应该使用」、加题。以后换了描述接着用这批题；新加的马上试一遍。"""
    changes = [q.change() for q in body.questions]
    return description_out(await descriptions.edit_questions(description_id, changes))


@router.post("/{description_id}/suggestion", response_model=DescriptionOut)
async def suggest_description(
    description_id: UUID, descriptions: DescriptionsDep
) -> DescriptionOut:
    """请系统写一段，用同一批题再试一遍。没有比现在好的，suggestion_state 是 no_better。"""
    return description_out(await descriptions.suggest(description_id))


@router.delete("/{description_id}/suggestion", response_model=DescriptionOut)
async def dismiss_suggestion(description_id: UUID, descriptions: DescriptionsDep) -> DescriptionOut:
    return description_out(await descriptions.dismiss(description_id))
