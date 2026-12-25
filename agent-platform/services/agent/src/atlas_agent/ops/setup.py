"""新租户初始化在 Atlas（c4-model/agent/code-tenant-setup.html）：开通租户时读 Atlas 的应用配置，
按配置把新企业配好（用户 12-09 定：新企业有什么只在 Atlas 的配置里定，代码里不写死）。

    skills           技能：按 setup.skills 经技能应用的内部接口从技能市场装进新企业
    mcp_services     MCP 服务：按 setup.mcp_services 经 MCP 网关的内部接口替新企业登记（首个管理员
                     是所有者；登记文件格式，上游密钥先放在配置里）
    general_agent    通用助手：按运营维护的配置建一个普通智能体，归首个管理员；启用、共享给全公司
                     「可使用」、企业还没有首页默认就设为默认；带上前两项里配了要带的
    service_models   系统功能模型：会话标题、记忆补记、自动模式判断器里还没配的，都配成选中的模型

    GET/PUT /ops/v1/tenant-setup/skills          运营中心看、改要装的技能（全平台一份）
    GET/PUT /ops/v1/tenant-setup/mcp-services    运营中心看、改要登记的 MCP 服务（密钥只回末 4 位）
    GET/PUT /ops/v1/tenant-setup/general-agent   运营中心看、改通用助手的配置（全平台一份）

★ 通用助手不是内置智能体：建好以后企业想改就改、想删就删。租户设置里的「一键创建」用同一个
  GeneralAgentSeeder、同一份配置。
★ 只挑全员可选（公有）的对话模型，不越过模型管理员；Key 不另外分配：模型平台建 Key 时默认带上
  全部公有对话模型。
★ 每一步都能重做：按标识 general 找已建的，只补没做完的步骤（运营接口库的初始化记录只记做完的）。
★ 四项按上面的顺序做：先装技能、登记 MCP 服务，通用助手才带得上。开通时 Atlas 排在技能应用、
  MCP 网关、模型平台之后（它们先建好这个租户）。
★ 通用助手配置里的技能、MCP 工具、浏览器是「想要的」：建的时候只带上这个企业用得上的（技能装了、
  MCP 工具公开、部署开了浏览器），带不上的写进结果，不卡住开通。
★ 一个技能装不上、一个服务登记不上（市场里没有、内容不对）不影响别的，写进结果；连不上技能应用、
  MCP 网关、模型平台是暂时性的问题，整个创建失败，运营中心重试。
★ 企业没开通 MCP 网关、模型平台：是明确的回答，那一项跳过。当成暂时性的问题会一直重试，开通做不完，
  企业连停用、关闭都不行。
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Any, Literal
from uuid import UUID

from atlas_engine.contracts import ApprovalMode, InvalidSpec
from atlas_engine.contracts.mcp_naming import SERVER_NAME_PATTERN, parse_tool_id, tool_id
from atlas_engine.runtime.tool_registry import BUILTIN_TOOLS
from atlas_kmsclient import KmsError
from atlas_opsapi import OperatorStamp, SetupContext, SetupItem, SetupOutcome
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from sqlalchemy import select

from .. import kms as atlas_kms
from ..browser.plan import check_browser
from ..db.models import Agent, ServiceModel
from ..db.session import get_sessionmaker
from ..outbound import CallIdentity, current_identity, use_identity
from ..providers.llm.model_platform import ModelPlatformClient, ModelPlatformRejected
from ..providers.mcp import GatewayRejected, make_mcp_catalog, provision_service
from ..redisx import shared_notices, shared_redis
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
    SkillRefIn,
    SuggestedQuestions,
)
from ..services.agent import AgentService
from ..services.service_models import PURPOSES, SERVICE_CLIENT_TYPE, ServiceModelService
from ..skills import skill_directory
from ..skills.client import SkillClient

if TYPE_CHECKING:
    from atlas_appconfig import AppConfig, ConfigKey

    from ..auth.uc import UCClient
    from ..params import RuntimeConfig, RuntimeKeys
    from ..settings import Settings

__all__ = [
    "GENERAL_SLUG",
    "GeneralAgentItem",
    "GeneralAgentSeeder",
    "GeneralAgentTemplate",
    "McpServiceSpec",
    "McpServicesItem",
    "ModelChooser",
    "SeedResult",
    "ServiceModelItem",
    "SetupContentOps",
    "SetupStore",
    "SkillsItem",
    "TemplateStore",
]

logger = logging.getLogger(__name__)

#: 通用助手的固定标识：重做时按它找已建的
GENERAL_SLUG = "general"
#: 系统功能（会话标题、记忆补记、判断器）共用的平台服务 Key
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

    ★ 不含知识集这类各企业不一样的东西：知识库只有「使用者能读的全部」开或关。
    ★ 技能、MCP 工具默认空：带哪些由运营在Atlas 运营的「新企业初始化」里配，不写在代码里。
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
    #: MCP 工具（mcp:服务名:工具名）：建的时候只带上企业里公开的（平台服务所有企业都有）
    mcp_tools: list[str] = Field(default_factory=list, max_length=50)
    #: 技能（slug）：建的时候钉企业里装的最新版本；企业里没有的不带
    skills: list[str] = Field(default_factory=list, max_length=32)
    #: 浏览器：开了换浏览器沙箱、自动带浏览器技能（系统参数 browser.skill）；部署没开浏览器就不开
    browser: bool = False
    #: 知识库「使用者能读的全部」；关了就是不查知识库
    knowledge_all_readable: bool = True
    approval_mode: ApprovalMode = "auto"
    #: 首页上的推荐问题：不依赖企业资料、装好就能做的事
    suggested_questions: SuggestedQuestions = Field(
        default_factory=lambda: ["整理本周的工作周报", "分析一份表格数据", "帮我写一个脚本"]
    )
    #: 模型偏好：按顺序取本企业第一个可用的公有对话模型
    model_preference: list[str] = Field(default_factory=lambda: ["qwen4-35b-a3b"], max_length=20)

    def to_create(self, model: str, *, slug: str = GENERAL_SLUG) -> AgentCreate:
        spec = AgentSpecIn(
            system_prompt=self.system_prompt,
            model=ModelSpecIn(model=model),
            tool_names=[*self.tool_names, *self.mcp_tools],
            # 不写版本：保存时钉成企业里装的最新版本
            skills=[SkillRefIn(slug=s) for s in self.skills],
            browser=self.browser,
            knowledge=KnowledgeSpecIn(
                scope="all_readable" if self.knowledge_all_readable else "selected"
            ),
            approval=ApprovalSpecIn(default_mode=self.approval_mode),
            # 压缩用智能体自己的模型：新企业未必有别的模型
            compaction=CompactionSpecIn(summarizer_model=""),
            suggested_questions=self.suggested_questions,
        )
        return AgentCreate(
            slug=slug,
            name=self.name,
            description=self.description,
            avatar_key=self.avatar_key,
            spec=spec,
            auth_subject="user",
        )

    def check(self, settings: Settings) -> None:
        """按保存智能体的规则校验（工具认识、写法、引擎的校验、浏览器的前提）。不对抛 ValueError
        （给运营人员看的话）。

        模型偏好、技能、MCP 工具不核对存在：各企业的不一样，建的时候再看带不带得上。
        """
        known = {t.name for t in BUILTIN_TOOLS if t.implemented}
        unknown = [t for t in self.tool_names if t not in known]
        if unknown:
            raise ValueError(f"不认识的工具：{', '.join(unknown)}")
        bad = [t for t in self.mcp_tools if parse_tool_id(t) is None]
        if bad:
            raise ValueError(f"MCP 工具要写成 mcp:服务名:工具名：{', '.join(bad)}")
        try:
            [SkillRefIn(slug=s) for s in self.skills]
        except ValidationError as exc:
            raise ValueError(f"技能标识不对（小写字母开头，字母、数字、连字符）：{exc}") from exc
        # 技能这时还没钉版本（建的时候才钉），引擎的校验不含技能
        spec = self.model_copy(update={"skills": []}).to_create("model").spec
        try:
            engine = spec.to_engine(slug=GENERAL_SLUG, name=self.name)
            engine.validate()
            check_browser(engine, settings)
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


class McpCredential(BaseModel):
    """上游凭据（和 MCP 网关登记文件的 credential 一样）。secret 读出来时不给，只给 secret_tail。

    ★ 上游密钥是机密：存进系统参数的是交 KMS 加密后的密文（sealed，密钥 atlas.setup-secret），
      不存明文；登记到 MCP 网关时才解开（SetupStore.registrations）。sealed、tail 只由 SetupStore
      写，页面传来的不认。
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["none", "apikey", "bearer", "header", "basic", "oauth2", "metadata", "mtls"] = (
        "none"
    )
    key: str | None = None
    where: str | None = None
    user: str | None = None
    token_url: str | None = None
    scope: str | None = None
    cert: str | None = None
    #: 明文：只在页面提交时有。★ 旧版本存进系统参数的也是它（kms-migrate 换成 sealed）
    secret: str | None = None
    #: secret 的 KMS 密文（存的是它）
    sealed: str | None = None
    #: secret 的末 4 位（给页面看）
    tail: str | None = None


class McpToolSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    effect: Literal["read", "write", "destructive"] = "read"
    mapping: dict[str, Any]


class McpServiceSpec(BaseModel):
    """新企业要登记的一个 MCP 服务：MCP 网关登记文件的格式（deploy/server/mcp-*.yaml）。

    可见性默认公开（企业里的智能体都能用，通用助手建的时候也能带上）；私有的要企业里的所有者
    再分配给智能体的 Key。
    """

    model_config = ConfigDict(extra="forbid")

    kind: Literal["mcp", "rest", "grpc"]
    name: str = Field(pattern=SERVER_NAME_PATTERN)
    display_name: str = Field(default="", max_length=100)
    description: str = ""
    visibility: Literal["public", "private"] = "public"
    pass_identity: bool = True
    connection: dict[str, Any]
    credential: McpCredential = McpCredential()
    selected: list[str] = Field(default_factory=list)
    tools: list[McpToolSpec] = Field(default_factory=list)

    def tool_ids(self) -> list[str]:
        """登记文件里挑的工具（mcp:服务名:工具名）。MCP 代理的工具从上游拉，这里不知道。"""
        return [tool_id(self.name, t.name) for t in self.tools]

    def masked(self) -> McpServiceView:
        cred = self.credential
        tail = cred.tail or (cred.secret or "").strip()[-4:]
        hidden = cred.model_copy(update={"secret": None, "sealed": None, "tail": None})
        return McpServiceView(
            **self.model_copy(update={"credential": hidden}).model_dump(),
            secret_tail=f"••••{tail}" if tail else "",
        )


class McpServiceView(McpServiceSpec):
    """读出来给运营中心看的：密钥不回，只给末 4 位。"""

    secret_tail: str = ""


class SetupSkills(BaseModel):
    #: 技能市场里的 slug，或 slug@版本
    skills: list[str] = Field(default_factory=list, max_length=64)

    def check(self) -> None:
        bad = [s for s in self.skills if not _SKILL_REF.match(s)]
        if bad:
            raise ValueError(f"技能要写成 slug 或 slug@版本：{', '.join(bad)}")
        if len(set(self.skills)) != len(self.skills):
            raise ValueError("技能写重复了")


_SKILL_REF = re.compile(r"^[a-z][a-z0-9-]{0,62}(@[1-9][0-9]*)?$")


def _with_credentials(
    services: Sequence[McpServiceSpec], creds: Sequence[McpCredential]
) -> list[McpServiceSpec]:
    return [s.model_copy(update={"credential": c}) for s, c in zip(services, creds, strict=True)]


class SetupStore:
    """要装的技能（系统参数 setup.skills）、要登记的 MCP 服务（setup.mcp_services，JSON）。

    ★ MCP 服务的上游密钥交 KMS 加密后再存（McpCredential.sealed）：系统参数的值是明文、管理界面里
      看得到，不能放机密。
    """

    def __init__(self, config: AppConfig, keys: RuntimeKeys) -> None:
        self._config = config
        self._keys = keys

    async def skills(self) -> list[str]:
        return list(await self._config.get(self._keys.setup_skills))

    async def put_skills(self, skills: list[str], *, by: str) -> None:
        await self._set(self._keys.setup_skills.name, skills, by=by)

    async def mcp_services(self) -> list[McpServiceSpec]:
        raw = await self._config.get(self._keys.setup_mcp_services)
        if not raw:
            return []
        try:
            return _SERVICES.validate_json(raw)
        except ValidationError:
            logger.warning("系统参数 setup.mcp_services 不是合法的服务清单，当作没配")
            return []

    async def put_mcp_services(self, services: list[McpServiceSpec], *, by: str) -> None:
        """没写密钥的沿用原来同名服务的（页面上只看得到末 4 位，没改就不传）。"""
        names = [s.name for s in services]
        if len(set(names)) != len(names):
            raise ValueError("服务名写重复了")
        before = {s.name: s.credential for s in await self.mcp_services()}
        creds = []
        for svc in services:
            old = before.get(svc.name)
            typed = bool((svc.credential.secret or "").strip())
            if not typed and old is not None and old.type == svc.credential.type:
                kept = {"secret": old.secret, "sealed": old.sealed, "tail": old.tail}
            else:
                kept = {"sealed": None, "tail": None}  # 这两个字段页面传来的不认
            creds.append(svc.credential.model_copy(update=kept))
        await self._save(_with_credentials(services, await self._sealed(creds)), by=by)

    async def registrations(self, services: list[McpServiceSpec]) -> list[dict[str, Any]]:
        """交给 MCP 网关的登记文件：密钥解开成明文，去掉只在这里用的字段。"""
        opened = await atlas_kms.get_kms().decrypt_many(
            [s.credential.sealed for s in services if s.credential.sealed]
        )
        plain = []
        for svc in services:
            cred, secret = svc.credential, svc.credential.secret
            if cred.sealed:
                found = opened[cred.sealed]
                if isinstance(found, KmsError):
                    raise found
                secret = found.get_secret_value()
            plain.append(cred.model_copy(update={"secret": secret, "sealed": None, "tail": None}))
        return [s.model_dump(exclude_none=True) for s in _with_credentials(services, plain)]

    async def seal_legacy(self, *, by: str) -> int:
        """旧版本存的明文密钥交 KMS 加密（命令行 kms-migrate）。→ 换了几个。可以重复跑。"""
        services = await self.mcp_services()
        legacy = [s for s in services if s.credential.secret and not s.credential.sealed]
        if not legacy:
            return 0
        sealed = await self._sealed([s.credential for s in services])
        await self._save(_with_credentials(services, sealed), by=by)
        return len(legacy)

    async def rewrap_secrets(self) -> int:
        """KMS 轮换以后，把旧版本加密的密钥换成主版本的（明文不出 KMS）。→ 换了几个。"""
        services = await self.mcp_services()
        old = [s.credential.sealed for s in services if s.credential.sealed]
        renewed: dict[str, str] = {}
        for before, after in zip(old, await atlas_kms.get_kms().rewrap_many(old), strict=True):
            if isinstance(after, KmsError):
                raise after
            if after != before:
                renewed[before] = after
        if renewed:
            creds = [
                s.credential.model_copy(
                    update={"sealed": renewed.get(s.credential.sealed or "", s.credential.sealed)}
                )
                for s in services
            ]
            await self._save(_with_credentials(services, creds), by="KMS 换新")
        return len(renewed)

    async def _sealed(self, creds: list[McpCredential]) -> list[McpCredential]:
        """没加密的（页面刚填的、旧版本存的明文）交 KMS 加密，已经是密文的原样。"""
        plain = {
            i: secret
            for i, c in enumerate(creds)
            if not c.sealed and (secret := (c.secret or "").strip())
        }
        sealed = await atlas_kms.get_kms().encrypt_many(SETUP_SECRET, list(plain.values()))
        new = dict(zip(plain, sealed, strict=True))
        return [
            c.model_copy(update={"secret": None, "sealed": new[i], "tail": plain[i][-4:]})
            if i in new
            else c.model_copy(update={"secret": None})
            for i, c in enumerate(creds)
        ]

    async def _save(self, services: list[McpServiceSpec], *, by: str) -> None:
        value = _SERVICES.dump_json(services, exclude_none=True).decode() if services else None
        await self._set(self._keys.setup_mcp_services.name, value, by=by)

    async def _set(self, name: str, value: Any, *, by: str) -> None:
        entry = await self._config.entry(name)
        await self._config.set(name, value, expected_version=entry.item.version, by=by)


_SERVICES: TypeAdapter[list[McpServiceSpec]] = TypeAdapter(list[McpServiceSpec])
#: 上游密钥用的 KMS 密钥
SETUP_SECRET = atlas_kms.SETUP_SECRET_KEY


# ───────────────────────────── 选模型、建通用助手


class ModelChooser:
    """按偏好取本企业模型目录里第一个可用的公有对话模型；偏好的都没有，取任意一个；都没有为 None。

    模型平台连不上照常抛错（暂时性的问题：开通重试）；企业没开通模型平台抛 ModelPlatformRejected。
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def pick(self, preference: Sequence[str]) -> str | None:
        usable = [
            m.name
            for m in await ModelPlatformClient(self._settings).current_catalog()
            if m.chat and m.visibility == "public"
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
    #: 配置里有、这个企业带不上的技能 / MCP 工具 / 浏览器（这次新建时才有）
    dropped: tuple[str, ...] = ()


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

    @property
    def settings(self) -> Settings:
        return self._settings

    async def can_use_atlas(self, uid: UUID) -> bool:
        """这个人在不在 Atlas 的可访问范围里（用户中心的授权快照）。"""
        return (await self._uc.authz(uid)).can_access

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
            dropped: tuple[str, ...] = ()
            status: str
            if agent is None or agent.status == "archived":
                # 删过的通用助手（归档）占着标识：另起一个标识，不复活企业删掉的那个
                slug = GENERAL_SLUG if agent is None else f"{GENERAL_SLUG}-{uuid.uuid4().hex[:6]}"
                template, dropped = await self.fit(template)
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
            agent_id,
            name,
            created,
            shared,
            made_default,
            await self._model_ready(agent_id, name),
            dropped,
        )

    async def fit(
        self, template: GeneralAgentTemplate
    ) -> tuple[GeneralAgentTemplate, tuple[str, ...]]:
        """只留这个企业用得上的技能、MCP 工具、浏览器 →（留下的配置，带不上的说明）。

        技能应用、MCP 网关连不上照常抛错（暂时性的问题：开通重试），不把要的东西悄悄丢掉。
        """
        dropped: list[str] = []
        skills = template.skills
        if skills:
            latest = await skill_directory(self._settings).latest_many(skills)
            have = [s for s in skills if s in latest and latest[s].status == "published"]
            dropped += [f"技能 {s}（企业里没有）" for s in skills if s not in have]
            skills = have
        tools = template.mcp_tools
        if tools:
            try:
                public = (
                    (await make_mcp_catalog(self._settings, shared_redis())).public_access()
                    if self._settings.mcp_gateway_url
                    else {}
                )
            except GatewayRejected as exc:  # 比如企业没开通 MCP 网关：不带，不让开通一直重试
                public = {}
                dropped += [f"MCP 工具 {t}（{exc}）" for t in tools]
                tools = []
            usable = []
            for t in tools:
                found = parse_tool_id(t)
                if found is not None and found[1] in public.get(found[0], ()):
                    usable.append(t)
            dropped += [f"MCP 工具 {t}（企业里没有这个公开工具）" for t in tools if t not in usable]
            tools = usable
        browser = template.browser
        if browser:
            spec = template.model_copy(update={"skills": []}).to_create("model").spec
            try:
                check_browser(spec.to_engine(slug=GENERAL_SLUG, name=template.name), self._settings)
            except InvalidSpec as exc:
                dropped.append(f"浏览器（{exc}）")
                browser = False
        fitted = template.model_copy(
            update={"skills": skills, "mcp_tools": tools, "browser": browser}
        )
        return fitted, tuple(dropped)

    async def _share(self, service: AgentService, agent_id: UUID, owner: UUID) -> bool:
        """共享给根部门含下级「可使用」；已经共享过就不再加。没找到根部门 → 假。"""
        root = next((d for d in await self._uc.depts_tree() if not d.get("parent_id")), None)
        if root is None:
            logger.warning("没找到企业的根部门，通用助手 %s 没共享给全公司", agent_id)
            return False
        for grant in await service.sharing.grants(agent_id):
            subject = grant.get("subject") or {}
            if subject.get("type") == "DEPT" and str(subject.get("id")) == str(root["id"]):
                return True
        await service.sharing.grant(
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
            return (await ModelPlatformClient(self._settings).agent_key(agent_id, name)).allows(
                model
            )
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
            # 运营中心开通的企业，应用默认无人可用（等企业自己配使用范围）：首个管理员还用不了
            # Atlas 时建不出归他的智能体（用户中心不让他当数字员工的负责人）。跳过，等企业引导里
            # 一键创建
            if not await self._seeder.can_use_atlas(ctx.admin_uuid):
                return SetupOutcome.skipped(
                    self.code, "首个管理员还不能使用 Atlas（企业还没配应用的使用范围）"
                )
            try:
                model = await self._chooser.pick(template.model_preference)
            except ModelPlatformRejected as exc:  # 企业没开通模型平台：没有模型可用
                return SetupOutcome.skipped(self.code, str(exc))
            if model is None:
                return SetupOutcome.skipped(self.code, "没有可用的公有对话模型")
            result = await self._seeder.seed(ctx.admin_uuid, model, template=template)
        note = model + (f"；没带上：{'、'.join(result.dropped)}" if result.dropped else "")
        return SetupOutcome.done(self.code, note, ref=str(result.agent_id))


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
            try:
                model = await self._chooser.pick((await self._store.get()).model_preference)
            except ModelPlatformRejected as exc:
                return SetupOutcome.skipped(self.code, str(exc))
            if model is None:
                return SetupOutcome.skipped(self.code, "没有可用的公有对话模型")
            key = await ModelPlatformClient(self._settings).current_key(
                SERVICE_CLIENT_TYPE,
                SERVICE_CLIENT_CODE,
                ensure_name=SERVICE_CLIENT_NAME,
            )
            if key is None or not key.allows(model):
                return SetupOutcome.skipped(
                    self.code, f"系统功能的模型 Key 里没有 {model}，要模型管理员分配"
                )
            async with get_sessionmaker()() as session:
                service = ServiceModelService(session, self._settings, shared_notices())
                await service.set_many(
                    missing,
                    client_type=SERVICE_CLIENT_TYPE,
                    client_code=SERVICE_CLIENT_CODE,
                    model=model,
                    actor=ctx.admin_uuid,
                )
                await session.commit()
        return SetupOutcome.done(
            self.code, f"{model}（{'、'.join(PURPOSES[p].name for p in missing)}）"
        )


async def install_skills(settings: Settings, refs: list[str]) -> dict[str, Any]:
    """经技能应用的内部接口按清单从市场装进当前租户 → {installed: [...], skipped: [...]}。"""
    client = SkillClient(settings.skill_base_url)
    return dict(await client.post("/internal/market/install", {"skills": refs}))


class SkillsItem(SetupItem):
    code = "skills"
    name = "技能"
    description = "按配置（系统参数 setup.skills）从技能市场装技能"

    def __init__(self, settings: Settings, store: SetupStore) -> None:
        self._settings = settings
        self._store = store

    async def run(self, ctx: SetupContext) -> SetupOutcome:
        refs = await self._store.skills()
        if not refs:
            return SetupOutcome.skipped(self.code, "没有配置要装的技能")
        if not self._settings.skill_base_url:
            return SetupOutcome.skipped(self.code, "这个部署没接技能应用")
        report = await install_skills(self._settings, refs)
        # 紧接着建的通用助手要看到刚装的
        skill_directory(self._settings).forget()
        done = [f"{i['slug']} v{i['version']}" for i in report.get("installed") or ()]
        missed = [f"{i['ref']}（{i['reason']}）" for i in report.get("skipped") or ()]
        if not done:
            return SetupOutcome.skipped(self.code, "都没装上：" + "、".join(missed))
        note = "、".join(done) + (f"；没装上：{'、'.join(missed)}" if missed else "")
        return SetupOutcome.done(self.code, note)


class McpServicesItem(SetupItem):
    code = "mcp_services"
    name = "MCP 服务"
    description = "按配置（系统参数 setup.mcp_services）在 MCP 网关替企业登记服务，归首个管理员"

    def __init__(self, settings: Settings, store: SetupStore) -> None:
        self._settings = settings
        self._store = store

    async def run(self, ctx: SetupContext) -> SetupOutcome:
        services = await self._store.mcp_services()
        if not services:
            return SetupOutcome.skipped(self.code, "没有配置要登记的 MCP 服务")
        if not self._settings.mcp_gateway_url:
            return SetupOutcome.skipped(self.code, "这个部署没接 MCP 网关")
        if ctx.admin_uuid is None:
            return SetupOutcome.skipped(self.code, "不知道企业的首个管理员（服务要有所有者）")
        created: list[str] = []
        existed: list[str] = []
        rejected: list[str] = []
        with acting_as(ctx.tenant_uuid, ctx.admin_uuid):
            specs = await self._store.registrations(services)
            # 逐个：每个服务登记时要连它自己的上游、写它自己的结果，一个没登记上不影响别的
            for svc, spec in zip(services, specs, strict=True):
                try:
                    new = await provision_service(self._settings, spec, ctx.admin_uuid)
                except GatewayRejected as exc:
                    rejected.append(f"{svc.name}（{exc}）")
                    continue
                (created if new else existed).append(svc.name)
        if not created and not existed:
            return SetupOutcome.skipped(self.code, "都没登记上：" + "、".join(rejected))
        parts = [
            f"登记了 {'、'.join(created)}" if created else "",
            f"已有 {'、'.join(existed)}" if existed else "",
            f"没登记上：{'、'.join(rejected)}" if rejected else "",
        ]
        return SetupOutcome.done(self.code, "；".join(p for p in parts if p))


# ───────────────────────────── 运营接口：新租户初始化的配置

#: 开通时装哪些技能、登记哪些 MCP 服务
SetupContentOps = APIRouter(tags=["ops"])
#: 通用助手的配置
GeneralAgentTemplateOps = APIRouter(prefix="/tenant-setup/general-agent", tags=["ops"])


async def _operator(request: Request) -> OperatorStamp:
    return await request.app.state.ops_guard.verify(request)


Operator = Annotated[OperatorStamp, Depends(_operator)]


def _seeder(request: Request) -> GeneralAgentSeeder:
    return request.app.state.general_agent_seeder


Seeder = Annotated[GeneralAgentSeeder, Depends(_seeder)]


def _setup_store(request: Request) -> SetupStore:
    return request.app.state.setup_store


Store = Annotated[SetupStore, Depends(_setup_store)]


@SetupContentOps.get("/tenant-setup/skills", response_model=SetupSkills)
async def get_skills(_: Operator, store: Store) -> SetupSkills:
    return SetupSkills(skills=await store.skills())


@SetupContentOps.put("/tenant-setup/skills", response_model=SetupSkills)
async def put_skills(body: SetupSkills, stamp: Operator, store: Store) -> SetupSkills:
    """改了只影响以后开通的企业。市场里有没有不核对：开通时装不上的写进结果。"""
    try:
        body.check()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await store.put_skills(body.skills, by=stamp.who)
    return await get_skills(stamp, store)


class McpServicesOut(BaseModel):
    services: list[McpServiceView]


class McpServicesIn(BaseModel):
    #: 密钥留空 = 沿用原来同名服务的
    services: list[McpServiceSpec] = Field(default_factory=list, max_length=20)


@SetupContentOps.get("/tenant-setup/mcp-services", response_model=McpServicesOut)
async def get_mcp_services(_: Operator, store: Store) -> McpServicesOut:
    return McpServicesOut(services=[s.masked() for s in await store.mcp_services()])


@SetupContentOps.put("/tenant-setup/mcp-services", response_model=McpServicesOut)
async def put_mcp_services(body: McpServicesIn, stamp: Operator, store: Store) -> McpServicesOut:
    """改了只影响以后开通的企业；已经登记进企业的是企业自己的，不跟着变。"""
    try:
        await store.put_mcp_services(body.services, by=stamp.who)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return await get_mcp_services(stamp, store)


class BuiltinToolOut(BaseModel):
    name: str
    display_name: str
    description: str


class GeneralAgentTemplateOut(BaseModel):
    template: GeneralAgentTemplate
    #: 改过（不是内置那份）
    customized: bool
    #: 内置那份：页面上「恢复内置」用
    builtin: GeneralAgentTemplate
    #: 能勾的内置工具（Atlas 的工具注册表，和编辑器里的叫法一样）：运营中心不再自己写一份
    tools: list[BuiltinToolOut] = []


class GeneralAgentTemplateIn(BaseModel):
    #: null = 恢复内置那份
    template: GeneralAgentTemplate | None


@GeneralAgentTemplateOps.get("", response_model=GeneralAgentTemplateOut)
async def get_template(_: Operator, seeder: Seeder) -> GeneralAgentTemplateOut:
    return GeneralAgentTemplateOut(
        template=await seeder.store.get(),
        customized=await seeder.store.customized(),
        builtin=GeneralAgentTemplate(),
        tools=[
            BuiltinToolOut(name=t.name, display_name=t.display_name, description=t.description)
            for t in BUILTIN_TOOLS
            if t.implemented
        ],
    )


@GeneralAgentTemplateOps.put("", response_model=GeneralAgentTemplateOut)
async def put_template(
    body: GeneralAgentTemplateIn, stamp: Operator, seeder: Seeder
) -> GeneralAgentTemplateOut:
    """改了只影响以后建的通用助手；已经建好的是企业自己的，不跟着变。"""
    if body.template is not None:
        try:
            body.template.check(seeder.settings)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    await seeder.store.put(body.template, by=stamp.who)
    return await get_template(stamp, seeder)
