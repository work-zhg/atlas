from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from atlas_skill.schemas import VERSION_BATCH_MAX, SkillCatalogItem, SkillVersionOut
from atlas_tenancy import TenantScope
from pydantic import BaseModel

from ..i18n import t
from ..redisx import shared_redis
from .client import SkillClient, SkillServiceUnavailable

if TYPE_CHECKING:
    from ..settings import Settings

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


SkillKey = tuple[str, int]


class SkillNotFound(LookupError):
    pass


class SkillDirectory(Protocol):
    configured: bool

    async def catalog(self) -> list[SkillCatalogItem]: ...
    async def get_many(self, keys: Iterable[SkillKey]) -> dict[SkillKey, SkillVersionOut]: ...
    async def latest_many(self, slugs: Iterable[str]) -> dict[str, SkillVersionOut]: ...
    async def get(self, slug: str, version: int) -> SkillVersionOut: ...
    async def latest(self, slug: str) -> SkillVersionOut | None: ...
    def forget(self) -> None: ...
    async def revoked(self) -> frozenset[SkillKey]: ...


class _SingleReads:
    async def get_many(self, keys: Iterable[SkillKey]) -> dict[SkillKey, SkillVersionOut]:
        raise NotImplementedError

    async def latest_many(self, slugs: Iterable[str]) -> dict[str, SkillVersionOut]:
        raise NotImplementedError

    async def get(self, slug: str, version: int) -> SkillVersionOut:
        found = (await self.get_many([(slug, version)])).get((slug, version))
        if found is None:
            raise SkillNotFound(t("skill.missingVersion", slug=slug, version=version))
        return found

    async def latest(self, slug: str) -> SkillVersionOut | None:
        return (await self.latest_many([slug])).get(slug)


class VersionCache:
    def __init__(self, cache_dir: Path | None) -> None:
        self._cache_dir = cache_dir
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
            tmp.replace(path)
        except OSError:
            logger.warning("写技能缓存失败（不影响本次使用）：%s", path, exc_info=True)


class CatalogSnapshot(BaseModel):
    items: list[SkillCatalogItem]
    fetched_at: float


class SnapshotStore(Protocol):
    async def load(self, tenant: str) -> CatalogSnapshot | None: ...
    async def save(self, tenant: str, snapshot: CatalogSnapshot) -> None: ...


class RedisSnapshots:
    KEEP_S = 7 * 86_400

    def __init__(self, redis: Callable[[], Any]) -> None:
        self._redis = redis

    async def load(self, tenant: str) -> CatalogSnapshot | None:
        try:
            raw = await self._redis().get(self._key(tenant))
            return CatalogSnapshot.model_validate_json(raw) if raw else None
        except Exception:
            logger.warning("读不到 Redis 里的技能目录", exc_info=True)
            return None

    async def save(self, tenant: str, snapshot: CatalogSnapshot) -> None:
        try:
            await self._redis().set(self._key(tenant), snapshot.model_dump_json(), ex=self.KEEP_S)
        except Exception:
            logger.warning("技能目录没能存进 Redis", exc_info=True)

    @staticmethod
    def _key(tenant: str) -> str:
        return f"atlas:skill:catalog:{tenant}"


@dataclass
class _Held:
    snapshot: CatalogSnapshot
    checked_at: float


class StatusCache:
    STALE_ALARM_S = 600.0

    def __init__(self, client: SkillClient, ttl_s: float, snapshots: SnapshotStore) -> None:
        self._client = client
        self._ttl = ttl_s
        self._snapshots = snapshots
        self._held: dict[str, _Held] = {}

    async def catalog(self) -> list[SkillCatalogItem]:
        tenant = _tenant()
        held = self._held.get(tenant)
        if held is not None and time.monotonic() - held.checked_at < self._ttl:
            return held.snapshot.items
        try:
            raw = await self._client.get("/internal/skills/catalog")
        except SkillServiceUnavailable:
            snapshot = await self._last(tenant)
            if snapshot is None:
                raise
        else:
            items = [SkillCatalogItem.model_validate(item) for item in raw]
            snapshot = CatalogSnapshot(items=items, fetched_at=time.time())
            await self._snapshots.save(tenant, snapshot)
        self._held[tenant] = _Held(snapshot, time.monotonic())
        return snapshot.items

    async def _last(self, tenant: str) -> CatalogSnapshot | None:
        held = self._held.get(tenant)
        known = [s for s in (held and held.snapshot, await self._snapshots.load(tenant)) if s]
        if not known:
            return None
        latest = max(known, key=lambda s: s.fetched_at)
        age = time.time() - latest.fetched_at
        logger.log(
            logging.ERROR if age > self.STALE_ALARM_S else logging.WARNING,
            "拉不到技能目录，用的是 %.0f 秒前的结果；这之后下架的技能还没有生效",
            age,
        )
        return latest

    def forget(self) -> None:
        self._held.pop(_tenant(), None)


class HttpSkillDirectory(_SingleReads):
    configured = True

    def __init__(
        self,
        client: SkillClient,
        *,
        cache_dir: Path | None,
        status_ttl_s: float,
        snapshots: SnapshotStore,
    ) -> None:
        self._client = client
        self._versions = VersionCache(cache_dir)
        self._status = StatusCache(client, status_ttl_s, snapshots)

    async def catalog(self) -> list[SkillCatalogItem]:
        return await self._status.catalog()

    async def get_many(self, keys: Iterable[SkillKey]) -> dict[SkillKey, SkillVersionOut]:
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
        try:
            catalog = await self.catalog()
        except SkillServiceUnavailable:
            return {}
        return {(item.slug, v.version): v.status for item in catalog for v in item.versions}


def _tenant() -> str:
    return str(TenantScope.require())


class UnconfiguredSkillDirectory(_SingleReads):
    configured = False

    async def catalog(self) -> list[SkillCatalogItem]:
        return []

    async def get_many(self, keys: Iterable[SkillKey]) -> dict[SkillKey, SkillVersionOut]:
        raise SkillServiceUnavailable(t("skill.notConnected"))

    async def latest_many(self, slugs: Iterable[str]) -> dict[str, SkillVersionOut]:
        return {}

    def forget(self) -> None:
        return None

    async def revoked(self) -> frozenset[SkillKey]:
        return frozenset()


class FakeSkillDirectory(_SingleReads):
    configured = True

    def __init__(self, versions: Iterable[SkillVersionOut] = ()) -> None:
        self.versions: dict[SkillKey, SkillVersionOut] = {(v.slug, v.version): v for v in versions}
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


_override: SkillDirectory | None = None
_instances: dict[tuple[str, str, float], HttpSkillDirectory] = {}


def override_skill_directory(directory: SkillDirectory | None) -> None:
    global _override
    _override = directory


def skill_directory(settings: Settings) -> SkillDirectory:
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
            snapshots=RedisSnapshots(shared_redis),
        )
    return _instances[key]
