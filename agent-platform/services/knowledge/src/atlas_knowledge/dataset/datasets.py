"""知识库的增删改查（同 Dify services/dataset_service.py 的 DatasetService 部分）。

★ 不存向量模型和 collection：建库时发 DatasetCreated，由向量索引登记第 1 个索引版本。
★ 删库、加字段只发事件（dataset/events.py），各领域删、建自己的数据。
"""

from __future__ import annotations

import asyncio
import builtins
import logging
import re
from typing import Any, ClassVar
from uuid import UUID, uuid4

from atlas_tenancy import TenantNaming
from atlas_ucclient import GrantInfo
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.auth import Principal
from ..access.permission import DatasetAccess, Visibility
from ..access.perms import Grant
from ..db.models import METADATA_TYPES, VISIBILITIES, Dataset, MetadataField
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..models.embedding import DEFAULT_EMBEDDING_MODEL
from ..runtime import Runtime
from .enhancements import normalize_enhancements
from .events import DatasetCreated, DatasetDeleted, MetadataFieldDefined
from .fields import BUILTIN_FIELDS
from .metadata import field_def
from .repository import DatasetRepository
from .retrieval_config import (
    RetrievalConfig,
    suggested_thresholds,
)
from .sets import KnowledgeSetService

__all__ = ["DatasetService"]

logger = logging.getLogger(__name__)

#: 建库时的共享预设（同 Dify DatasetPermissionEnum 的取值）：只在新建时用来写用户中心的初始授权，
#: 之后的共享以用户中心为准。all_team 是旧调用方的「全员可见」= 公有
_PRESETS = ("only_me", "all_team", "partial_members")


#: 元数据字段名
_FIELD_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


class SharingPreset:
    """建私有库时的共享预设 → 用户中心的初始授权。只在新建时用，之后的共享以用户中心为准。"""

    _LEVEL: ClassVar[dict[str, str]] = {"read": "READ", "write": "WRITE"}

    @classmethod
    def grants(cls, owner: str, preset: str, members: Any) -> list[Grant]:
        """Owner 给建库的人；partial_members 再加上指定的成员。"""
        out = [Grant("OWNER", "user", owner)]
        if preset == "partial_members":
            out += [
                Grant(cls._LEVEL[level], "user", pid)
                for pid, level in cls._members(members)
                if pid != owner
            ]
        return out

    @staticmethod
    def _members(raw: Any) -> list[tuple[str, str]]:
        """新建时 partial_members 预设的成员：[{id, level: read|write}] 或 [id]。"""
        out: list[tuple[str, str]] = []
        for item in raw or []:
            if isinstance(item, str):
                pid, level = item, "read"
            else:
                pid, level = str(item.get("id") or ""), str(item.get("level") or "read")
            if not pid:
                continue
            if level not in ("read", "write"):
                raise Invalid("成员权限只能是 read 或 write")
            out.append((pid, level))
        return out


def _uuid(raw: Any, label: str) -> UUID:
    try:
        return UUID(str(raw))
    except ValueError as exc:
        raise Invalid(f"{label} id 格式错误") from exc


class DatasetService:
    def __init__(self, session: AsyncSession, rt: Runtime) -> None:
        self._s = session
        self._rt = rt
        self._repo = DatasetRepository(session)
        #: 最近一次 list 的可见性（接口层据此给每行标上「我的权限」，不必再问用户中心）
        self.last_visibility: Visibility | None = None

    async def access(self, dataset_uuid: UUID, p: Principal) -> DatasetAccess:
        return await self._rt.access.dataset(self._s, dataset_uuid, p)

    # ------------------------------------------------------------------ 查询

    async def list(
        self,
        p: Principal,
        *,
        page: int = 1,
        limit: int = 20,
        keyword: str | None = None,
        set_uuid: UUID | None = None,
    ) -> tuple[list[Dataset], int]:
        vis = await self._rt.access.visible(p)
        self.last_visibility = vis
        return await self._repo.page(
            vis.clause, set_uuid=set_uuid, keyword=keyword, page=page, limit=limit
        )

    async def stats(self, dataset_uuids: builtins.list[UUID]) -> dict[UUID, dict[str, int]]:
        found = await self._repo.stats(dataset_uuids)
        return {u: {"document_count": c, "word_count": w} for u, (c, w) in found.items()}

    # ------------------------------------------------------------------ 共享（用户中心数据权限）

    async def grants(self, access: DatasetAccess) -> builtins.list[GrantInfo]:
        return await self._rt.perms.acl(str(access.ds.uuid))

    def _operator(self, access: DatasetAccess) -> str:
        access.require_admin()
        return access.p.auth_uid

    async def add_grants(self, access: DatasetAccess, grants: builtins.list[Grant]) -> None:
        await self._rt.perms.grant(str(access.ds.uuid), self._operator(access), grants)

    async def _own_acl(self, access: DatasetAccess, acl_id: str) -> None:
        """授权行必须属于这个库 —— 用户中心只校验它属于本应用的数据编码。"""
        if acl_id not in {a["id"] for a in await self.grants(access)}:
            raise NotFound("授权不存在")

    async def update_grant(
        self, access: DatasetAccess, acl_id: str, *, level: str | None, include_sub: bool | None
    ) -> None:
        operator = self._operator(access)
        await self._own_acl(access, acl_id)
        await self._rt.perms.update(acl_id, operator, level=level, include_sub=include_sub)

    async def revoke_grant(self, access: DatasetAccess, acl_id: str) -> None:
        operator = self._operator(access)
        await self._own_acl(access, acl_id)
        await self._rt.perms.revoke(acl_id, operator)

    # ------------------------------------------------------------------ 写

    async def create(self, p: Principal, body: dict[str, Any]) -> Dataset:
        if not p.has("kb:create"):
            raise Forbidden("没有新建知识库的权限")
        name = str(body.get("name") or "").strip()
        if not name:
            raise Invalid("请填写知识库名称")
        permission = body.get("permission") or "only_me"
        if permission not in _PRESETS:
            raise Invalid("可见范围只能是 only_me / all_team / partial_members")
        # 公有 = 任何人可读（不再给根部门授只读）；旧调用方的「全员可见」就是公有
        vis = body.get("visibility") or ("public" if permission == "all_team" else "private")
        if vis not in VISIBILITIES:
            raise Invalid("可见性只能是 public（公有）或 private（私有）")
        doc_form = body.get("doc_form") or "text_model"
        if doc_form not in ("text_model", "hierarchical_model"):
            raise Invalid("分段结构只能是通用（text_model）或父子（hierarchical_model）")
        provider = body.get("embedding_provider") or "fastembed"
        model_name = body.get("embedding_model")
        if not model_name:
            # 没指定：用系统参数定的默认模型（模型平台上的），没定就用镜像里的本地模型
            remote = await self._rt.storage_capacity.config.get(DEFAULT_EMBEDDING_MODEL)
            if remote:
                provider, model_name = "openai_compatible", remote
            else:
                model_name = self._rt.settings.embedding_model
        model = await asyncio.to_thread(self._rt.registry.embedding, provider, model_name)
        dataset_uuid = uuid4()
        sets = KnowledgeSetService(self._s, self._rt)
        if body.get("set_id"):
            set_uuid = (await sets.manageable(_uuid(body["set_id"], "知识集"), p)).uuid
        else:
            # 没指定知识集（旧调用方）：配一个同名、同 id 的
            set_uuid = (await sets.create(p, {"name": name}, set_uuid=dataset_uuid)).uuid
        ds = Dataset(
            uuid=dataset_uuid,
            name=name[:255],
            description=str(body.get("description") or ""),
            icon=str(body.get("icon") or "📚")[:64],
            owner_id=p.auth_uid,
            set_uuid=set_uuid,
            visibility=vis,
            retrieval_config=RetrievalConfig.for_new_dataset(
                body.get("retrieval_config"),
                suggested=await suggested_thresholds(self._rt.storage_capacity.config, model_name),
            ),
            enhancements=normalize_enhancements(body.get("enhancements")),
            doc_form=doc_form,
            # 第一层目录是租户：删租户时整个目录一起删
            storage_prefix=TenantNaming.object_prefix(
                self._rt.settings.oss_prefix, str(dataset_uuid)
            ),
            created_by=p.uid,
        )
        await self._repo.add(ds)
        # 向量索引登记第 1 个索引版本（建库时选的模型）
        await self._rt.events.publish(
            self._s,
            self._rt,
            DatasetCreated(ds, provider, model_name, model.dim, actor=p.uid),
        )
        # 用户中心的初始授权：OWNER = 按谁判的那个人（auth-uid；人直接操作时就是建库人），
        # 再加预设（全员只读 / 指定成员）。
        # ★ 在本事务提交前写：用户中心失败则整个新建回滚；反过来本地提交失败只会
        #   在用户中心留下一条没有库的授权，删库清理时一并清掉
        await self._rt.perms.create(
            str(ds.uuid), ds.name, SharingPreset.grants(p.auth_uid, permission, body.get("members"))
        )
        return ds

    async def update(self, access: DatasetAccess, body: dict[str, Any]) -> Dataset:
        """改库的设置。换向量模型不在这里：那是新建一个索引版本（IndexVersions.change_model）。"""
        ds = access.ds
        access.require_write()
        if "name" in body:
            name = str(body["name"] or "").strip()
            if not name:
                raise Invalid("知识库名称不能为空")
            if name[:255] != ds.name:
                ds.name = name[:255]
                await self._rt.perms.rename(str(ds.uuid), ds.name)
        if "description" in body:
            ds.description = str(body["description"] or "")
        if "icon" in body:
            ds.icon = str(body["icon"] or "📚")[:64]
        if "retrieval_config" in body:
            ds.retrieval_config = RetrievalConfig.normalize(body["retrieval_config"])
        if "enhancements" in body:
            # 只影响之后入库（或重新入库）的文档
            ds.enhancements = {**normalize_enhancements(body["enhancements"])}
        if "doc_form" in body and body["doc_form"] != ds.doc_form:
            if await self._repo.stats([ds.uuid]):
                raise Invalid("已有文档的知识库不能更改分段结构")
            if body["doc_form"] not in ("text_model", "hierarchical_model"):
                raise Invalid("分段结构只能是 text_model 或 hierarchical_model")
            ds.doc_form = body["doc_form"]
        if "visibility" in body and body["visibility"] != ds.visibility:
            access.require_admin()
            if body["visibility"] not in VISIBILITIES:
                raise Invalid("可见性只能是 public（公有）或 private（私有）")
            ds.visibility = body["visibility"]
        if "set_id" in body and _uuid(body["set_id"], "知识集") != ds.set_uuid:
            # 移到别的知识集：库的 Owner，且是目标知识集的维护人
            access.require_admin()
            target = await KnowledgeSetService(self._s, self._rt).manageable(
                _uuid(body["set_id"], "知识集"), access.p, doing="往里面移知识库"
            )
            ds.set_uuid = target.uuid
        if "permission" in body or "members" in body:
            raise Invalid("可见范围改在「共享」里设置（/v1/datasets/{id}/grants）")
        await self._s.flush()
        return ds

    async def delete(self, access: DatasetAccess) -> None:
        """发 DatasetDeleted，各领域删自己的数据（wiring.py）；最后清用户中心里的授权。"""
        access.require_admin()
        ds = access.ds
        await self._rt.events.publish(self._s, self._rt, DatasetDeleted(ds))
        await self._repo.delete(ds)
        await self._rt.perms.cleanup(str(ds.uuid))

    # ------------------------------------------------------------------ 元数据字段

    async def list_fields(self, access: DatasetAccess) -> builtins.list[MetadataField]:
        return await self._repo.fields([access.ds.uuid])

    async def create_field(self, access: DatasetAccess, body: dict[str, Any]) -> MetadataField:
        access.require_admin()
        name = str(body.get("name") or "").strip()
        if not _FIELD_NAME.match(name):
            raise Invalid("字段名只能用字母、数字、下划线，且不以数字开头")
        if name in BUILTIN_FIELDS:
            raise Invalid(f"{name} 是内置字段")
        ftype = body.get("type") or "string"
        if ftype not in METADATA_TYPES:
            raise Invalid(f"字段类型只能是 {' / '.join(METADATA_TYPES)}")
        options = [str(x).strip() for x in body.get("options") or [] if str(x).strip()]
        if ftype == "enum" and not options:
            raise Invalid("枚举字段需要可选值")
        if name in {f.name for f in await self._repo.fields([access.ds.uuid])}:
            raise Conflict(f"字段 {name} 已存在")
        row = MetadataField(
            dataset_uuid=access.ds.uuid,
            name=name,
            type=ftype,
            description=str(body.get("description") or ""),
            options=options or None,
            multi=bool(body.get("multi", False)),
            llm_extract=bool(body.get("llm_extract", False)),
        )
        await self._repo.add_field(row)
        await self._rt.events.publish(
            self._s, self._rt, MetadataFieldDefined(access.ds.uuid, field_def(row))
        )
        return row

    async def delete_field(self, access: DatasetAccess, name: str) -> None:
        """只删定义；文档上已赋的值留着（不再参与过滤），重新定义同名字段即恢复。"""
        access.require_admin()
        if not await self._repo.drop_field(access.ds.uuid, name):
            raise NotFound("字段不存在")
