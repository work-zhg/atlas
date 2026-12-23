"""技能目录（设计 §7.1）。

两层缓存，依据是技能应用的**不可变契约**：

  版本内容（描述、文件清单、content_hash）  内存 + 磁盘，永久
      已发布版本永不修改。将来有人想给它加 TTL，要先推翻那条契约。
  可变状态（status、下架清单、latest）      TTL（默认 60s）；拉取失败继续用上一次结果
      下架要在一分钟内生效；技能应用短暂不可用不能让运行时停摆。

技能应用不可用时：用过的版本照常装配；只有首次用到的版本会失败。

★ 两层缓存都按租户分（多租户）：技能归租户，两个租户的 demo@v1 可以是完全不同的内容。租户取当前的
  租户上下文（和发给技能应用的 X-Tenant-Id 是同一个）；没有租户上下文就报错，不按「没有租户」查。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from atlas_skill.schemas import VERSION_BATCH_MAX, SkillCatalogItem, SkillVersionOut
from atlas_tenancy import TenantScope

from .client import SkillClient, SkillServiceUnavailable

if TYPE_CHECKING:
    from ..config import Settings

logger = logging.getLogger(__name__)

__all__ = [
    "FakeSkillDirectory",
    "HttpSkillDirectory",
    "SkillDirectory",
    "SkillNotFound",
    "UnconfiguredSkillDirectory",
    "override_skill_directory",
    "skill_directory",
]


#: 一个技能版本：(slug, 版本号)
SkillKey = tuple[str, int]


class SkillNotFound(LookupError):
    """技能应用明确说没有这个技能 / 版本（或它只是个未发布的上传）。"""


class SkillDirectory(Protocol):
    """★ 取多个技能用 get_many / latest_many（一次请求），不要循环调 get / latest。"""

    #: False = 没接技能应用（兼容接入前的行为，见 Settings.skill_base_url）
    configured: bool

    async def catalog(self) -> list[SkillCatalogItem]: ...
    #: 没有的不在结果里
    async def get_many(self, keys: Iterable[SkillKey]) -> dict[SkillKey, SkillVersionOut]: ...
    #: slug → 最新的已发布版本；没有这个技能、没有已发布版本的不在结果里
    async def latest_many(self, slugs: Iterable[str]) -> dict[str, SkillVersionOut]: ...
    #: 单个；没有抛 SkillNotFound
    async def get(self, slug: str, version: int) -> SkillVersionOut: ...
    async def latest(self, slug: str) -> SkillVersionOut | None: ...
    #: 刚给当前租户装了技能（开通新租户）：下次重新拉目录
    def forget(self) -> None: ...
    async def revoked(self) -> frozenset[SkillKey]: ...


# ───────────────────────────────────────────── 实现


class _SingleReads:
    """单个取 = 批量取的特例：三个实现共用，只写批量的。"""

    async def get_many(self, keys: Iterable[SkillKey]) -> dict[SkillKey, SkillVersionOut]:
        raise NotImplementedError

    async def latest_many(self, slugs: Iterable[str]) -> dict[str, SkillVersionOut]:
        raise NotImplementedError

    async def get(self, slug: str, version: int) -> SkillVersionOut:
        found = (await self.get_many([(slug, version)])).get((slug, version))
        if found is None:
            raise SkillNotFound(f"技能 {slug} v{version} 不存在或未发布")
        return found

    async def latest(self, slug: str) -> SkillVersionOut | None:
        return (await self.latest_many([slug])).get(slug)


class VersionCache:
    """版本内容：内存 + 磁盘，永久有效 —— 已发布的版本永不修改（技能应用的不可变契约）。"""

    def __init__(self, cache_dir: Path | None) -> None:
        self._cache_dir = cache_dir
        #: (租户, slug, 版本) → 内容
        self._content: dict[tuple[str, str, int], SkillVersionOut] = {}

    def get(self, tenant: str, key: SkillKey) -> SkillVersionOut | None:
        content = self._content.get((tenant, *key)) or self._from_disk(tenant, *key)
        if content is not None:
            self._content[(tenant, *key)] = content
        return content

    def put(self, tenant: str, content: SkillVersionOut) -> None:
        self._to_disk(tenant, content)
        self._content[(tenant, content.slug, content.version)] = content

    def _path(self, tenant: str, slug: str, version: int) -> Path | None:
        # 多租户之前的 skills/{slug}/{版本}.json 不再读（不知道是哪个租户的）
        return (
            None
            if self._cache_dir is None
            else self._cache_dir / "skills" / tenant / slug / f"{version}.json"
        )

    def _from_disk(self, tenant: str, slug: str, version: int) -> SkillVersionOut | None:
        path = self._path(tenant, slug, version)
        if path is None or not path.exists():
            return None
        try:
            return SkillVersionOut.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("技能缓存损坏，丢弃：%s", path, exc_info=True)
            return None

    def _to_disk(self, tenant: str, content: SkillVersionOut) -> None:
        path = self._path(tenant, content.slug, content.version)
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(content.model_dump_json(), encoding="utf-8")
            tmp.replace(path)  # 原子替换：并发写入不会留下半个文件
        except OSError:
            logger.warning("写技能缓存失败（不影响本次使用）：%s", path, exc_info=True)


class StatusCache:
    """可变状态（状态、下架清单、最新版）：按租户各一份目录，过了 TTL 重新拉。"""

    def __init__(self, client: SkillClient, ttl_s: float) -> None:
        self._client = client
        self._ttl = ttl_s
        #: 租户 → (目录, 拉到的时刻)
        self._catalogs: dict[str, tuple[list[SkillCatalogItem], float]] = {}

    async def catalog(self) -> list[SkillCatalogItem]:
        tenant = _tenant()
        cached = self._catalogs.get(tenant)
        if cached is not None and time.monotonic() - cached[1] < self._ttl:
            return cached[0]
        try:
            raw = await self._client.get("/internal/skills/catalog")
        except SkillServiceUnavailable:
            if cached is None:
                raise
            # ★ 可变状态拉不到时用上一次的：下架晚生效一会儿，好过整个运行时停摆
            logger.warning(
                "技能目录刷新失败，继续使用 %.0fs 前的结果", time.monotonic() - cached[1]
            )
            # 一个 TTL 后再试，不要每次调用都去撞
            self._catalogs[tenant] = (cached[0], time.monotonic())
            return cached[0]
        catalog = [SkillCatalogItem.model_validate(item) for item in raw]
        self._catalogs[tenant] = (catalog, time.monotonic())
        return catalog

    def forget(self) -> None:
        self._catalogs.pop(_tenant(), None)


class HttpSkillDirectory(_SingleReads):
    configured = True

    def __init__(self, client: SkillClient, *, cache_dir: Path | None, status_ttl_s: float) -> None:
        self._client = client
        self._versions = VersionCache(cache_dir)
        self._status = StatusCache(client, status_ttl_s)

    async def catalog(self) -> list[SkillCatalogItem]:
        return await self._status.catalog()

    async def get_many(self, keys: Iterable[SkillKey]) -> dict[SkillKey, SkillVersionOut]:
        """内容先看内存、磁盘，没有的合成一次请求；状态取目录里此刻的。"""
        tenant = _tenant()
        found: dict[SkillKey, SkillVersionOut] = {}
        missing: list[SkillKey] = []
        for key in dict.fromkeys(keys):
            content = self._versions.get(tenant, key)
            if content is None:
                missing.append(key)
            else:
                found[key] = content
        for content in await self._fetch(missing):
            self._versions.put(tenant, content)
            found[(content.slug, content.version)] = content
        statuses = await self._statuses() if found else {}
        return {
            key: content.model_copy(update={"status": statuses[key]})
            if key in statuses
            else content
            for key, content in found.items()
        }

    async def latest_many(self, slugs: Iterable[str]) -> dict[str, SkillVersionOut]:
        wanted = set(slugs)
        if not wanted:
            return {}
        found = await self.get_many(
            (item.slug, item.latest)
            for item in await self.catalog()
            if item.slug in wanted and item.latest is not None
        )
        return {slug: content for (slug, _), content in found.items()}

    def forget(self) -> None:
        self._status.forget()

    async def revoked(self) -> frozenset[SkillKey]:
        return frozenset(
            (item.slug, v.version)
            for item in await self.catalog()
            for v in item.versions
            if v.status == "revoked"
        )

    # ------------------------------------------------------------------ 内部

    async def _fetch(self, keys: list[SkillKey]) -> list[SkillVersionOut]:
        out: list[SkillVersionOut] = []
        for start in range(0, len(keys), VERSION_BATCH_MAX):
            batch = keys[start : start + VERSION_BATCH_MAX]
            rows = await self._client.post(
                "/internal/skills/versions/batch",
                {"refs": [{"slug": slug, "version": version} for slug, version in batch]},
            )
            out += [SkillVersionOut.model_validate(row) for row in rows]
        return out

    async def _statuses(self) -> Mapping[SkillKey, str]:
        """目录里每个版本此刻的状态。连目录都没拉到过：空的（用内容里记录的状态）。"""
        try:
            catalog = await self.catalog()
        except SkillServiceUnavailable:
            return {}
        return {(item.slug, v.version): v.status for item in catalog for v in item.versions}


def _tenant() -> str:
    return str(TenantScope.require())


class UnconfiguredSkillDirectory(_SingleReads):
    """没接技能应用。技能照旧按 spec 里钉死的 (slug, version) 投送，只是查不到元数据。"""

    configured = False

    async def catalog(self) -> list[SkillCatalogItem]:
        return []

    async def get_many(self, keys: Iterable[SkillKey]) -> dict[SkillKey, SkillVersionOut]:
        raise SkillServiceUnavailable("未接入技能应用（SKILL_BASE_URL），无法查询技能元数据")

    async def latest_many(self, slugs: Iterable[str]) -> dict[str, SkillVersionOut]:
        return {}

    def forget(self) -> None:
        return None

    async def revoked(self) -> frozenset[SkillKey]:
        return frozenset()


class FakeSkillDirectory(_SingleReads):
    """内存实现，单测用：不起 atlas-skill 也能测运行时的技能逻辑。"""

    configured = True

    def __init__(self, versions: Iterable[SkillVersionOut] = ()) -> None:
        self.versions: dict[SkillKey, SkillVersionOut] = {(v.slug, v.version): v for v in versions}
        #: 取了几次（测试断言「次数不随技能个数增长」）
        self.reads = 0

    def add(self, slug: str, version: int, description: str = "", **kw: object) -> SkillVersionOut:
        v = SkillVersionOut(
            slug=slug,
            version=version,
            status=kw.pop("status", "published"),  # type: ignore[arg-type]
            description=description or f"{slug} 的描述",
            content_hash=f"sha256:{slug}{version}",
            size_bytes=1,
            file_count=1,
            has_scripts=False,
            **kw,  # type: ignore[arg-type]
        )
        self.versions[(slug, version)] = v
        return v

    def set_status(self, slug: str, version: int, status: str) -> None:
        self.versions[(slug, version)] = self.versions[(slug, version)].model_copy(
            update={"status": status}
        )

    async def catalog(self) -> list[SkillCatalogItem]:
        from atlas_skill.schemas import SkillVersionBrief

        slugs = sorted({s for s, _ in self.versions})
        out = []
        for slug in slugs:
            vs = sorted(
                (v for (s, _), v in self.versions.items() if s == slug), key=lambda v: v.version
            )
            latest = next((v for v in reversed(vs) if v.status == "published"), None)
            out.append(
                SkillCatalogItem(
                    slug=slug,
                    source="builtin",
                    latest=latest.version if latest else None,
                    description=latest.description if latest else None,
                    has_scripts=latest.has_scripts if latest else None,
                    versions=[SkillVersionBrief(version=v.version, status=v.status) for v in vs],
                )
            )
        return out

    async def get_many(self, keys: Iterable[SkillKey]) -> dict[SkillKey, SkillVersionOut]:
        self.reads += 1
        return {key: self.versions[key] for key in keys if key in self.versions}

    async def latest_many(self, slugs: Iterable[str]) -> dict[str, SkillVersionOut]:
        self.reads += 1
        latest = {item.slug: item.latest for item in await self.catalog()}
        return {
            slug: self.versions[(slug, version)]
            for slug in slugs
            if (version := latest.get(slug)) is not None
        }

    def forget(self) -> None:
        return None

    async def revoked(self) -> frozenset[SkillKey]:
        return frozenset(k for k, v in self.versions.items() if v.status == "revoked")


# ───────────────────────────────────────────── 进程级单例

_override: SkillDirectory | None = None
_instances: dict[tuple[str, str, str, float], HttpSkillDirectory] = {}


def override_skill_directory(directory: SkillDirectory | None) -> None:
    """测试用：让所有调用方拿到同一个假目录。传 None 恢复。"""
    global _override
    _override = directory


def skill_directory(settings: Settings) -> SkillDirectory:
    """★ 进程级单例：缓存要跨请求、跨 run 共享，每次新建就等于没有缓存。"""
    if _override is not None:
        return _override
    if not settings.skill_base_url:
        return UnconfiguredSkillDirectory()
    key = (
        settings.skill_base_url,
        str(settings.skill_cache_dir),
        settings.skill_status_ttl_s,
    )
    if key not in _instances:
        _instances[key] = HttpSkillDirectory(
            SkillClient(settings.skill_base_url),
            cache_dir=settings.skill_cache_dir,
            status_ttl_s=settings.skill_status_ttl_s,
        )
    return _instances[key]
