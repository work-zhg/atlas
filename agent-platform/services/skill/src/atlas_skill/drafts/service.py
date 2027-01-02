from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field

from atlas_base import uuid7
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.control import Principal
from ..audit import AuditLog
from ..check.package import RawPackage, ScanBlocked
from ..check.report import CheckReport
from ..check.rules import apply_fixes
from ..check.scanner import ParsedSkill, StructureCheck, only_description_changed, with_description
from ..check.service import PackageCheck
from ..check.targets import MANUAL
from ..db.models import Skill, SkillVersion
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..schemas import FixIn
from ..settings import SkillSettings
from ..store.objects import SkillStorage
from ..store.store import SkillStore
from ..versions.pipeline import PublishPipeline
from ..versions.repository import SkillRepository
from ..versions.status import DraftOrigin, VersionStatus
from .approvals import Approvals
from .reports import DraftReports
from .rules import DraftRules
from .stage import DraftStage

logger = logging.getLogger(__name__)

__all__ = ["DraftService", "NameLookup"]

NameLookup = Callable[[Collection[str]], Awaitable[Mapping[str, str]]]


async def _no_names(_: Collection[str]) -> Mapping[str, str]:
    return {}


@dataclass
class DraftService:
    session: AsyncSession
    storage: SkillStorage
    settings: SkillSettings
    who: Principal
    names: NameLookup = _no_names
    _to_delete: list[str] = field(default_factory=list, init=False, repr=False)

    def __post_init__(self) -> None:
        self.store = SkillStore(self.storage)
        self.repo = SkillRepository(self.session)
        self.reports = DraftReports(self.session)
        self.approvals = Approvals(self.session)
        self.pipeline = PublishPipeline(self.repo, self.store)

    async def commit(self) -> None:
        await self.session.commit()
        prefixes, self._to_delete = self._to_delete, []
        # 逐个：一次请求只换掉一两份草稿，各删各的目录
        for prefix in prefixes:
            await self.store.delete(prefix)

    async def upload(self, pkg: RawPackage, *, expected: str | None = None) -> SkillVersion:
        parsed = self._parse(pkg)
        if expected is not None and parsed.slug != expected:
            raise Invalid(t("draft.otherSkill", name=parsed.slug, slug=expected))
        skill = await self.repo.lock_skill(parsed.slug)
        if skill is None:
            skill = await self._new_skill(parsed.slug)
        else:
            DraftRules.check_source(skill)
        draft = await self.repo.draft_of(skill)
        if draft is not None:
            await self._check_mine(draft)
            self._check_editing(draft)
        same = await self.repo.same_content(skill, parsed.content_hash)
        if same is not None:
            raise Conflict(t("upload.sameContent", slug=parsed.slug, same=same))
        if draft is None:
            draft = self._new_draft(skill, await self.repo.in_use(skill))
        else:
            draft.forget_review()
        await self._put(draft, pkg, parsed, origin=DraftOrigin.UPLOAD)
        await self._flush(t("upload.busy", slug=parsed.slug))
        self._audit("skill.upload", draft, content_hash=parsed.content_hash)
        return draft

    async def read(self, slug: str) -> SkillVersion:
        draft = await self._find(slug)
        if not DraftRules.can_see(draft, self.who):
            raise NotFound(t("draft.notFound", slug=slug))
        return draft

    async def read_file(self, slug: str, path: str) -> bytes:
        draft = await self.read(slug)
        if all(f["path"] != path for f in draft.files):
            raise NotFound(t("file.notFound", path=path))
        return await self.store.read(draft.storage_key, path)

    async def edit_file(self, slug: str, path: str, text: str) -> SkillVersion:
        draft = await self._editable(slug)
        meta = next((f for f in draft.files if f["path"] == path), None)
        if meta is None:
            raise NotFound(t("file.notFound", path=path))
        if meta["kind"] == "binary":
            raise Invalid(t("draft.notText", path=path))
        await self._rewrite(draft, {path: text})
        self._audit("skill.edit", draft, path=path)
        return draft

    async def apply_fixes(self, slug: str, wanted: Sequence[FixIn]) -> SkillVersion:
        draft = await self._editable(slug)
        risks = {(p.path, p.finding.id): p for p in (await self.reports.of(draft)).risks}
        chosen = [risks.get((w.path, w.id)) for w in wanted]
        fixes: dict[str, dict[int, str]] = {}
        for one in chosen:
            if one is None or one.finding.fix is None:
                raise Conflict(t("draft.fixGone"))
            fixes.setdefault(one.path, {})[one.finding.line] = one.finding.fix
        if draft.origin == DraftOrigin.DESCRIPTION:
            text = apply_fixes(draft.description, fixes[MANUAL]).strip()
            await self._describe(draft, text)
        else:
            files = await self.store.read_tree(draft.storage_key)
            await self._rewrite(
                draft,
                {
                    path: apply_fixes(files[path].decode("utf-8", errors="replace"), lines)
                    for path, lines in fixes.items()
                },
                files=files,
            )
        self._audit("skill.fix", draft, paths=sorted(fixes))
        return draft

    async def describe(self, slug: str, text: str) -> SkillVersion:
        text = text.strip()
        skill = await self._skill(slug)
        DraftRules.check_source(skill)
        draft = await self.repo.draft_of(skill)
        if draft is None:
            draft = await self._copy_in_use(skill, text)
        else:
            await self._check_mine(draft)
            self._check_editing(draft)
            await self._describe(draft, text)
        self._audit("skill.describe", draft)
        return draft

    async def recheck(self, slug: str) -> SkillVersion:
        draft = await self._editable(slug)
        draft.await_check()
        await self.session.flush()
        return draft

    async def submit(self, slug: str, reason: str) -> SkillVersion:
        draft = await self._editable(slug)
        stage = await self.stage(draft)
        if stage is DraftStage.CHECKING:
            raise Conflict(t("draft.checking"))
        if stage is DraftStage.READY:
            raise Conflict(t("draft.noApprovalNeeded"))
        draft.submit(reason)
        await self.session.flush()
        self._audit("skill.submit", draft, reason=reason)
        return draft

    async def withdraw(self, slug: str) -> SkillVersion:
        draft = await self._find(slug, lock=True)
        await self._check_mine(draft)
        self._check_in_review(draft)
        draft.withdraw()
        await self.session.flush()
        self._audit("skill.withdraw", draft)
        return draft

    async def approve(self, slug: str) -> SkillVersion:
        draft = await self._find(slug, lock=True)
        self._check_in_review(draft)
        report = await self.reports.of(draft)
        await self.approvals.grant(
            draft.skill_uuid, report.open(), by=self.who.user, reason=draft.submit_reason or ""
        )
        draft.decided(self.who.user, None)
        await self.session.flush()
        self._audit(
            "skill.approve",
            draft,
            uploaded_by=draft.uploaded_by,
            reason=draft.submit_reason,
            items=sorted({one.grant.item.value for one in report.open()}),
        )
        return draft

    async def reject(self, slug: str, note: str) -> SkillVersion:
        draft = await self._find(slug, lock=True)
        self._check_in_review(draft)
        draft.decided(self.who.user, note)
        await self.session.flush()
        self._audit("skill.reject", draft, uploaded_by=draft.uploaded_by, note=note)
        return draft

    async def publish(self, slug: str) -> SkillVersion:
        draft = await self._editable(slug)
        report = await self.reports.of(draft)
        stage = DraftStage.of(draft, report)
        if stage is DraftStage.CHECKING:
            raise Conflict(t("draft.checking"))
        if stage is not DraftStage.READY:
            raise Conflict(t("draft.notReady", count=len(report.open())))
        await self._verify(draft)
        draft.scan_result = report.out().model_dump(mode="json")
        self._to_delete.append(await self.pipeline.publish(draft, actor=self.who.user))
        return draft

    async def discard(self, slug: str) -> None:
        draft = await self._find(slug, lock=True)
        if not DraftRules.can_drop(draft, self.who):
            raise NotFound(t("draft.notFound", slug=slug))
        self._audit("skill.discard", draft, uploaded_by=draft.uploaded_by)
        self._to_delete.append(draft.storage_key)
        skill = draft.skill
        await self.session.delete(draft)
        await self.session.flush()
        if not await self.repo.has_versions(skill):
            await self.approvals.forget(skill.uuid)
            await self.session.delete(skill)
            await self.session.flush()

    async def report(self, draft: SkillVersion) -> CheckReport:
        return await self.reports.of(draft)

    async def stage(self, draft: SkillVersion) -> DraftStage:
        return DraftStage.of(draft, await self.reports.of(draft))

    def _parse(self, pkg: RawPackage) -> ParsedSkill:
        return PackageCheck.parse(pkg, description_max=self.settings.skill_description_max_chars)

    async def _skill(self, slug: str) -> Skill:
        skill = await self.repo.lock_skill(slug)
        if skill is None:
            raise NotFound(t("skill.notFound", slug=slug))
        return skill

    async def _find(self, slug: str, *, lock: bool = False) -> SkillVersion:
        skill = await (self.repo.lock_skill(slug) if lock else self.repo.skill(slug))
        draft = await self.repo.draft_of(skill) if skill is not None else None
        if draft is None:
            raise NotFound(t("draft.notFound", slug=slug))
        return draft

    async def _editable(self, slug: str) -> SkillVersion:
        draft = await self._find(slug, lock=True)
        await self._check_mine(draft)
        self._check_editing(draft)
        return draft

    async def _check_mine(self, draft: SkillVersion) -> None:
        if DraftRules.owns(draft, self.who):
            return
        name = (await self.names([draft.uploaded_by])).get(draft.uploaded_by)
        said = t("draft.taken", name=name) if name else t("draft.takenByOther")
        raise Conflict(said, slug=draft.slug, by=draft.uploaded_by)

    @staticmethod
    def _check_editing(draft: SkillVersion) -> None:
        if not draft.editing:
            raise Conflict(t("draft.withdrawFirst"))

    @staticmethod
    def _check_in_review(draft: SkillVersion) -> None:
        if draft.status != VersionStatus.PENDING_REVIEW:
            raise Conflict(t("draft.notInReview"))

    async def _new_skill(self, slug: str) -> Skill:
        skill = Skill(uuid=uuid7(), slug=slug, source="tenant", created_by=self.who.user)
        self.session.add(skill)
        await self._flush(t("upload.busy", slug=slug))
        return skill

    def _new_draft(self, skill: Skill, in_use: SkillVersion | None) -> SkillVersion:
        draft = SkillVersion(
            uuid=uuid7(),
            skill=skill,
            skill_uuid=skill.uuid,
            version=None,
            status=VersionStatus.DRAFT,
            storage_key="",
            scan_result={},
            base_version=in_use.version if in_use is not None else None,
            uploaded_by=self.who.user,
        )
        self.session.add(draft)
        return draft

    async def _copy_in_use(self, skill: Skill, text: str) -> SkillVersion:
        in_use = await self.repo.in_use(skill)
        if in_use is None:
            raise Conflict(t("draft.nothingInUse", slug=skill.slug))
        if in_use.description == text:
            raise Invalid(t("draft.sameDescription"))
        files = await self.store.read_tree(in_use.storage_key)
        files[MANUAL] = with_description(files[MANUAL].decode(), text).encode()
        pkg = RawPackage(files, {f["path"] for f in in_use.files if f.get("executable")})
        parsed = self._parse(pkg)
        draft = self._new_draft(skill, in_use)
        await self._put(draft, pkg, parsed, origin=DraftOrigin.DESCRIPTION)
        await self._flush(t("upload.busy", slug=skill.slug))
        return draft

    async def _describe(self, draft: SkillVersion, text: str) -> None:
        files = await self.store.read_tree(draft.storage_key)
        manual = with_description(files[MANUAL].decode(), text)
        await self._rewrite(draft, {MANUAL: manual}, files=files)

    async def _rewrite(
        self,
        draft: SkillVersion,
        changed: Mapping[str, str],
        *,
        files: dict[str, bytes] | None = None,
    ) -> None:
        before = files if files is not None else await self.store.read_tree(draft.storage_key)
        after = {**before, **{path: text.encode() for path, text in changed.items()}}
        for path in changed:
            if len(after[path]) > self.settings.skill_max_file_bytes:
                raise ScanBlocked("archive", [t("check.fileTooLarge", path=path)])
        pkg = RawPackage(after, {f["path"] for f in draft.files if f.get("executable")})
        parsed = self._parse(pkg)
        if parsed.slug != draft.slug:
            raise Invalid(t("draft.nameFixed", slug=draft.slug))
        if parsed.content_hash == draft.content_hash:
            return
        only_description = draft.origin == DraftOrigin.DESCRIPTION and (
            set(changed) == {MANUAL}
            and only_description_changed(before[MANUAL].decode(), changed[MANUAL])
        )
        origin = DraftOrigin.DESCRIPTION if only_description else DraftOrigin.UPLOAD
        await self._put(draft, pkg, parsed, origin=origin)
        await self.session.flush()

    async def _put(
        self, draft: SkillVersion, pkg: RawPackage, parsed: ParsedSkill, *, origin: DraftOrigin
    ) -> None:
        if draft.storage_key:
            self._to_delete.append(draft.storage_key)
        draft.storage_key = await self.store.put_draft(str(uuid7()), pkg.files)
        draft.replace_content(parsed, origin=origin)

    async def _verify(self, draft: SkillVersion) -> None:
        files = await self.store.read_tree(draft.storage_key)
        if StructureCheck.content_hash_of(StructureCheck.listed(files)) != draft.content_hash:
            logger.error("草稿 %s 的文件和检查过的不一致，不发布", draft.uuid)
            raise Conflict(t("draft.changedSinceCheck"))

    async def _flush(self, conflict: str) -> None:
        try:
            await self.session.flush()
        except IntegrityError as exc:
            raise Conflict(conflict) from exc

    def _audit(self, action: str, draft: SkillVersion, **detail: object) -> None:
        AuditLog.record(
            self.session,
            actor=self.who.user,
            action=action,
            target_kind="skill",
            target_id=draft.slug,
            **detail,
        )
