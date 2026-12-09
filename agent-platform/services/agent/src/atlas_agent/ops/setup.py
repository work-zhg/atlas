"""新租户初始化在 Atlas（c4-model/agent/code-tenant-setup.html）：两个初始化项、通用助手的配置。

    general_agent    通用助手：按运营维护的配置建一个普通智能体，归首个管理员；启用、共享给全公司
                     「可使用」、企业还没有首页默认就设为默认
    service_models   系统功能模型：会话标题、记忆补记、自动模式判断器里还没配的，都配成选中的模型

    GET/PUT /ops/v1/tenant-setup/general-agent   运营中心看、改通用助手的配置（全平台一份）

★ 通用助手不是内置智能体：建好以后企业想改就改、想删就删。租户设置里的「一键创建」用同一个
  GeneralAgentSeeder、同一份配置。
★ 只挑全员可选（公有）的对话模型，不越过模型管理员；Key 不另外分配：模型平台建 Key 时默认带上
  全部公有对话模型。
★ 每一步都能重做：按标识 general 找已建的，只补没做完的步骤（运营接口库的初始化记录只记做完的）。
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated
from uuid import UUID

from atlas_engine.contracts import ApprovalMode, InvalidSpec
from atlas_engine.runtime.tool_registry import BUILTIN_TOOLS
from atlas_opsapi import OperatorStamp, SetupContext, SetupItem, SetupOutcome
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from ..db.models import Agent, ServiceModel
from ..db.session import get_sessionmaker
from ..outbound import CallIdentity, current_identity, use_identity
from ..providers.llm.model_platform import agent_key, client_key, platform_catalog
from ..redisx import shared_redis
from ..repositories.agent import AgentRepository
from ..schemas.agent import (
    AgentCreate,
    AgentGrantCreate,
    AgentSpecIn,
    ApprovalSpecIn,
    CompactionSpecIn,
    GrantSubject,
    KnowledgeSpecIn,
    ModelSpecIn,
)
from ..services.agent import AgentService
from ..services.service_models import PURPOSES, ServiceModelService

if TYPE_CHECKING:
    from atlas_appconfig import AppConfig, ConfigKey

    from ..auth.uc import UCClient
    from ..config import Settings
    from ..runtime_config import RuntimeConfig

__all__ = [
    "GENERAL_SLUG",
    "GeneralAgentItem",
    "GeneralAgentSeeder",
    "GeneralAgentTemplate",
    "ModelChooser",
    "SeedResult",
    "ServiceModelItem",
    "TemplateStore",
    "router",
]

logger = logging.getLogger(__name__)

#: 通用助手的固定标识：重做时按它找已建的
GENERAL_SLUG = "general"
#: 系统功能（会话标题、记忆补记、判断器）共用的平台服务 Key
SERVICE_CLIENT_TYPE = "Service"
SERVICE_CLIENT_CODE = "atlas-system"
SERVICE_CLIENT_NAME = "Atlas 系统功能（会话标题、记忆补记、判断器）"

_GENERAL_PROMPT = """你是一个通用的工作助手，帮助用户完成写作、编程、数据分析、资料查找等各类任务。

工作方式：
- 复杂任务先列计划，再逐步完成
- 需要动手时直接在工作环境里执行，并说明做了什么
- 信息不足时先问清楚，不要猜
- 回答简洁，结论放在前面"""


# ───────────────────────────── 配置


class GeneralAgentTemplate(BaseModel):
    """通用助手的配置。没改过用这里的默认值（原来前端模板里「通用助手」那份）。

    ★ 不含知识集、技能、MCP 这类各企业不一样的东西：知识库只有「使用者能读的全部」开或关。
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="通用助手", min_length=1, max_length=128)
    description: str = Field(
        default="写代码、跑命令、查资料、整理文档都能做，记得你的偏好，能查你有权限的知识库。",
        max_length=2048,
    )
    avatar_key: str = Field(default="general", max_length=32)
    system_prompt: str = Field(default=_GENERAL_PROMPT, max_length=100_000)
    tool_names: list[str] = Field(
        default_factory=lambda: [
            "write_todos",
            "ask_user_question",
            "filesystem",
            "memory",
            "bash",
            "chart",
        ]
    )
    #: 知识库「使用者能读的全部」；关了就是不查知识库
    knowledge_all_readable: bool = True
    approval_mode: ApprovalMode = "auto"
    #: 模型偏好：按顺序取本企业第一个可用的公有对话模型
    model_preference: list[str] = Field(default_factory=lambda: ["qwen4-35b-a3b"], max_length=20)

    def to_create(self, model: str, *, slug: str = GENERAL_SLUG) -> AgentCreate:
        spec = AgentSpecIn(
            system_prompt=self.system_prompt,
            model=ModelSpecIn(model=model),
            tool_names=list(self.tool_names),
            knowledge=KnowledgeSpecIn(
                scope="all_readable" if self.knowledge_all_readable else "selected"
            ),
            approval=ApprovalSpecIn(default_mode=self.approval_mode),
            # 压缩用智能体自己的模型：新企业未必有别的模型
            compaction=CompactionSpecIn(summarizer_model=""),
        )
        return AgentCreate(
            slug=slug,
            name=self.name,
            description=self.description,
            avatar_key=self.avatar_key,
            spec=spec,
            auth_subject="user",
        )

    def check(self) -> None:
        """按保存智能体的规则校验（工具认识、引擎的校验）。不对抛 ValueError（给运营人员看的话）。

        模型偏好不核对存在：各企业的模型不一样，建的时候再选。
        """
        known = {t.name for t in BUILTIN_TOOLS if t.implemented}
        unknown = [t for t in self.tool_names if t not in known]
        if unknown:
            raise ValueError(f"不认识的工具：{', '.join(unknown)}")
        try:
            self.to_create("model").spec.to_engine(slug=GENERAL_SLUG, name=self.name).validate()
        except InvalidSpec as exc:
            raise ValueError(str(exc)) from exc


class TemplateStore:
    """通用助手的配置存在应用配置库的系统参数 setup.general_agent 里（JSON；空 = 内置那份）。"""

    def __init__(self, config: AppConfig, key: ConfigKey[str]) -> None:
        self._config = config
        self._key = key

    async def get(self) -> GeneralAgentTemplate:
        raw = await self._config.get(self._key)
        if not raw:
            return GeneralAgentTemplate()
        try:
            return GeneralAgentTemplate.model_validate_json(raw)
        except ValidationError:
            logger.warning("系统参数 %s 不是合法的通用助手配置，用内置那份", self._key.name)
            return GeneralAgentTemplate()

    async def customized(self) -> bool:
        return bool(await self._config.get(self._key))

    async def put(self, template: GeneralAgentTemplate | None, *, by: str) -> None:
        """None = 恢复内置那份。"""
        entry = await self._config.entry(self._key.name)
        await self._config.set(
            self._key.name,
            template.model_dump_json() if template is not None else None,
            expected_version=entry.item.version,
            by=by,
        )


# ───────────────────────────── 选模型、建通用助手


class ModelChooser:
    """按偏好取本企业模型目录里第一个可用的公有对话模型；偏好的都没有，取任意一个；都没有为 None。

    模型平台连不上照常抛错（暂时性的问题：开通重试）。
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def pick(self, preference: Sequence[str]) -> str | None:
        usable = [
            m.name
            for m in await platform_catalog(self._settings)
            if m.kind == "chat" and m.visibility == "public"
        ]
        return next((p for p in preference if p in usable), usable[0] if usable else None)


@dataclass(frozen=True)
class SeedResult:
    agent_id: UUID
    name: str
    created: bool
    #: 共享给了全公司（没找到根部门时为假）
    shared_to_all: bool
    #: 这次设成了首页默认（企业已有默认时为假）
    made_default: bool
    #: 智能体的模型 Key 里已有这个模型（马上能用）
    model_ready: bool


class GeneralAgentSeeder:
    """建通用助手：开通初始化和租户设置里的一键创建共用。在租户上下文里调。

    找标识 general 的智能体，没有就按配置建（以 owner 的身份、以使用者为权限）→ 启用 →
    共享给根部门含下级「可使用」→ 企业还没有首页默认就设为默认。做到一半再来一次，只补没做完的。
    """

    def __init__(
        self,
        settings: Settings,
        uc: UCClient,
        runtime_config: RuntimeConfig,
        store: TemplateStore,
    ) -> None:
        self._settings = settings
        self._uc = uc
        self._runtime = runtime_config
        self.store = store

    async def current_default(self) -> Agent | None:
        """企业现在的首页默认智能体（指向的已不存在、没启用的不算）。"""
        try:
            agent_id = UUID(await self._runtime.default_agent())
        except ValueError:
            return None
        async with get_sessionmaker()() as session:
            agent = await AgentRepository(session).get(agent_id)
        if agent is None or agent[0].status != "enabled":
            return None
        return agent[0]

    async def seed(
        self, owner: UUID, model: str, *, template: GeneralAgentTemplate | None = None
    ) -> SeedResult:
        template = template or await self.store.get()
        async with get_sessionmaker()() as session:
            service = AgentService(session, self._settings, shared_redis(), uc=self._uc)
            agent = await AgentRepository(session).get_by_slug(GENERAL_SLUG)
            created = False
            if agent is None or agent.status == "archived":
                # 删过的通用助手（归档）占着标识：另起一个标识，不复活企业删掉的那个
                slug = GENERAL_SLUG if agent is None else f"{GENERAL_SLUG}-{uuid.uuid4().hex[:6]}"
                out = await service.create(template.to_create(model, slug=slug), user_id=owner)
                await session.commit()
                agent_id, name, status, created = out.id, out.name, out.status, True
            else:
                agent_id, name, status = agent.agent_uuid, agent.name, agent.status
            if status != "enabled":
                await service.set_status(agent_id, "enabled")
                await session.commit()
            shared = await self._share(service, agent_id, owner)
        made_default = False
        if await self.current_default() is None:
            await self._runtime.set_default_agent(str(agent_id), by=str(owner))
            made_default = True
        return SeedResult(
            agent_id, name, created, shared, made_default, await self._model_ready(agent_id, name)
        )

    async def _share(self, service: AgentService, agent_id: UUID, owner: UUID) -> bool:
        """共享给根部门含下级「可使用」；已经共享过就不再加。没找到根部门 → 假。"""
        root = next((d for d in await self._uc.depts_tree() if not d.get("parent_id")), None)
        if root is None:
            logger.warning("没找到企业的根部门，通用助手 %s 没共享给全公司", agent_id)
            return False
        for grant in await service.grants(agent_id):
            subject = grant.get("subject") or {}
            if subject.get("type") == "DEPT" and str(subject.get("id")) == str(root["id"]):
                return True
        await service.add_grants(
            agent_id,
            AgentGrantCreate(
                level="READ", subjects=[GrantSubject(type="dept", id=str(root["id"]))]
            ),
            operator=owner,
        )
        return True

    async def _model_ready(self, agent_id: UUID, name: str) -> bool:
        """Key 里有没有它选的模型（尽力而为：平台连不上按没有）。"""
        try:
            async with get_sessionmaker()() as session:
                agent = await AgentRepository(session).get(agent_id)
            if agent is None:
                return False
            model = str(agent[1].spec.get("model", {}).get("model", ""))
            return (await agent_key(self._settings, agent_id, name)).allows(model)
        except Exception:  # 只是给页面的提示，不挡住
            logger.warning("查通用助手 %s 的模型 Key 失败", agent_id, exc_info=True)
            return False


@contextmanager
def acting_as(tenant: UUID, uid: UUID) -> Iterator[None]:
    """以首个管理员的名义调别的服务（用户中心、模型平台）：开通时没有请求可继承身份。"""
    before = current_identity()
    use_identity(CallIdentity(uid=uid, auth_uid=uid, tenant_id=str(tenant)))
    try:
        yield
    finally:
        use_identity(before)


# ───────────────────────────── 初始化项


class GeneralAgentItem(SetupItem):
    code = "general_agent"
    name = "通用助手"
    description = "按运营维护的配置建一个普通智能体，归首个管理员；启用、共享给全公司、设为首页默认"

    def __init__(self, seeder: GeneralAgentSeeder, chooser: ModelChooser) -> None:
        self._seeder = seeder
        self._chooser = chooser

    async def run(self, ctx: SetupContext) -> SetupOutcome:
        if ctx.admin_uuid is None:
            return SetupOutcome.skipped(self.code, "不知道企业的首个管理员")
        current = await self._seeder.current_default()
        # 默认就是上次建到一半的通用助手：接着补完；别的智能体：企业自己选过，不建
        if current is not None and current.slug != GENERAL_SLUG:
            return SetupOutcome.skipped(self.code, "已有首页默认智能体")
        template = await self._seeder.store.get()
        with acting_as(ctx.tenant_uuid, ctx.admin_uuid):
            model = await self._chooser.pick(template.model_preference)
            if model is None:
                return SetupOutcome.skipped(self.code, "没有可用的公有对话模型")
            result = await self._seeder.seed(ctx.admin_uuid, model, template=template)
        return SetupOutcome.done(self.code, model, ref=str(result.agent_id))


class ServiceModelItem(SetupItem):
    code = "service_models"
    name = "系统功能模型"
    description = "会话标题、记忆补记、自动模式判断器里还没配的，都配成默认对话模型"

    def __init__(self, settings: Settings, chooser: ModelChooser, store: TemplateStore) -> None:
        self._settings = settings
        self._chooser = chooser
        self._store = store

    async def run(self, ctx: SetupContext) -> SetupOutcome:
        if ctx.admin_uuid is None:
            return SetupOutcome.skipped(self.code, "不知道企业的首个管理员")
        async with get_sessionmaker()() as session:
            configured = set(await session.scalars(select(ServiceModel.purpose)))
        missing = [p for p in PURPOSES if p not in configured]
        if not missing:
            return SetupOutcome.skipped(self.code, "三种用途都已配好")
        with acting_as(ctx.tenant_uuid, ctx.admin_uuid):
            model = await self._chooser.pick((await self._store.get()).model_preference)
            if model is None:
                return SetupOutcome.skipped(self.code, "没有可用的公有对话模型")
            key = await client_key(
                self._settings,
                SERVICE_CLIENT_TYPE,
                SERVICE_CLIENT_CODE,
                ensure_name=SERVICE_CLIENT_NAME,
            )
            if key is None or not key.allows(model):
                return SetupOutcome.skipped(
                    self.code, f"系统功能的模型 Key 里没有 {model}，要模型管理员分配"
                )
            async with get_sessionmaker()() as session:
                service = ServiceModelService(session, self._settings)
                for purpose in missing:
                    await service.set(
                        purpose,
                        client_type=SERVICE_CLIENT_TYPE,
                        client_code=SERVICE_CLIENT_CODE,
                        model=model,
                        actor=ctx.admin_uuid,
                    )
                await session.commit()
        return SetupOutcome.done(self.code, f"{model}（{'、'.join(PURPOSES[p] for p in missing)}）")


# ───────────────────────────── 运营接口：通用助手的配置

router = APIRouter(tags=["ops"])


async def _operator(request: Request) -> OperatorStamp:
    return await request.app.state.ops_guard.verify(request)  # type: ignore[no-any-return]


Operator = Annotated[OperatorStamp, Depends(_operator)]


def _seeder(request: Request) -> GeneralAgentSeeder:
    return request.app.state.general_agent_seeder  # type: ignore[no-any-return]


Seeder = Annotated[GeneralAgentSeeder, Depends(_seeder)]


class TemplateOut(BaseModel):
    template: GeneralAgentTemplate
    #: 改过（不是内置那份）
    customized: bool
    #: 内置那份：页面上「恢复内置」用
    builtin: GeneralAgentTemplate


class TemplateIn(BaseModel):
    #: null = 恢复内置那份
    template: GeneralAgentTemplate | None


@router.get("/tenant-setup/general-agent", response_model=TemplateOut)
async def get_template(_: Operator, seeder: Seeder) -> TemplateOut:
    return TemplateOut(
        template=await seeder.store.get(),
        customized=await seeder.store.customized(),
        builtin=GeneralAgentTemplate(),
    )


@router.put("/tenant-setup/general-agent", response_model=TemplateOut)
async def put_template(body: TemplateIn, stamp: Operator, seeder: Seeder) -> TemplateOut:
    """改了只影响以后建的通用助手；已经建好的是企业自己的，不跟着变。"""
    if body.template is not None:
        try:
            body.template.check()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    await seeder.store.put(body.template, by=stamp.who)
    return await get_template(stamp, seeder)
