from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from atlas_engine.contracts import SkillRef

from ...domain.workspace_layout import WorkspaceLayout
from ...errors import CapabilityUnavailable
from ...i18n import t
from .objects import head_or_none

if TYPE_CHECKING:
    from collections.abc import Sequence

logger = logging.getLogger(__name__)

__all__ = [
    "COMPLETE_MARKER",
    "SkillMeta",
    "SkillResolver",
    "SkillUnavailable",
    "seed_session_skills",
    "skill_dir",
    "skill_refs_for",
]


COMPLETE_MARKER = ".atlas-copied"


class SkillUnavailable(CapabilityUnavailable):
    pass


@dataclass(frozen=True)
class SkillMeta:
    slug: str
    version: int
    description: str
    storage_key: str | None = None


class SkillResolver:
    def __init__(self, directory: Any) -> None:
        self._directory = directory

    async def resolve(
        self, refs: Sequence[Any], *, with_descriptions: bool = True
    ) -> tuple[list[SkillMeta], list[dict[str, Any]]]:
        if not refs:
            return [], []
        try:
            revoked = await self._directory.revoked()
        except CapabilityUnavailable:
            logger.warning("拉不到技能下架清单，本次不做下架过滤", exc_info=True)
            revoked = frozenset()

        skipped = [
            {"slug": r.slug, "version": r.version, "reason": "revoked"}
            for r in refs
            if (r.slug, r.version) in revoked
        ]
        wanted = [r for r in refs if (r.slug, r.version) not in revoked]
        known = (
            await self._directory.get_many([(r.slug, r.version) for r in wanted])
            if wanted and self._directory.configured
            else {}
        )
        metas: list[SkillMeta] = []
        for ref in wanted:
            description, storage_key = ref.slug, None
            if self._directory.configured:
                found = known.get((ref.slug, ref.version))
                if found is None:
                    raise SkillUnavailable(
                        t("skill.notInCatalog", slug=ref.slug, version=ref.version)
                    )
                storage_key = found.storage_key
                if with_descriptions:
                    description = found.description
            metas.append(
                SkillMeta(
                    slug=ref.slug,
                    version=ref.version,
                    description=description,
                    storage_key=storage_key,
                )
            )
        return metas, skipped


def skill_dir(slug: str, version: int | str) -> str:
    return WorkspaceLayout.data_path(WorkspaceLayout.skill(slug, version))


def skill_refs_for(metas: Sequence[SkillMeta]) -> list[SkillRef]:
    return [
        SkillRef(
            name=m.slug, description=m.description, path=f"{skill_dir(m.slug, m.version)}/SKILL.md"
        )
        for m in metas
    ]


_LEGACY_REPO = "_skills"


def _skill_prefix(meta: SkillMeta) -> str:
    if meta.storage_key:
        return meta.storage_key.rstrip("/") + "/"
    return f"{_LEGACY_REPO}/{meta.slug}/{meta.version}/"


async def seed_session_skills(fs: Any, metas: Sequence[SkillMeta]) -> list[SkillRef]:
    if not metas:
        return []
    for meta in metas:
        await asyncio.to_thread(_copy_one, fs, meta)
    return skill_refs_for(metas)


def _copy_one(fs: Any, meta: SkillMeta) -> None:
    src_prefix = _skill_prefix(meta)
    dst_prefix = fs.layout.key(WorkspaceLayout.skill(meta.slug, meta.version)) + "/"
    marker = f"{dst_prefix}{COMPLETE_MARKER}"
    if head_or_none(fs._s3, fs._bucket, marker) is not None:
        return

    keys: list[str] = []
    token: str | None = None
    while True:
        kwargs: dict[str, Any] = {"Bucket": fs._bucket, "Prefix": src_prefix, "MaxKeys": 1000}
        if token:
            kwargs["ContinuationToken"] = token
        page = fs._s3.list_objects_v2(**kwargs)
        keys.extend(item["Key"] for item in page.get("Contents", ()))
        token = page.get("NextContinuationToken")
        if not page.get("IsTruncated") or not token:
            break

    if not keys:
        msg = t("skill.notInStore", slug=meta.slug, version=meta.version)
        raise SkillUnavailable(msg)

    for key in keys:
        rel = key.removeprefix(src_prefix)
        fs._s3.copy_object(
            Bucket=fs._bucket,
            CopySource={"Bucket": fs._bucket, "Key": key},
            Key=f"{dst_prefix}{rel}",
        )
    fs._s3.put_object(Bucket=fs._bucket, Key=marker, Body=b"")
    logger.info("技能 %s@v%d 已拷入技能目录：%d 个对象", meta.slug, meta.version, len(keys))
