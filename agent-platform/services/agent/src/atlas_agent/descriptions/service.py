from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import DescriptionQuestion, DescriptionSubject, DescriptionTest
from ..errors import BadRequest, NotFound
from ..i18n import t
from .exam import Score
from .material import Answer, Material
from .repository import DescriptionRepository, Group, key_of
from .runner import DescriptionRunner
from .sources import DescriptionSources

__all__ = ["DescriptionResult", "DescriptionService", "QuestionChange"]

QUESTIONS_MAX = 40


@dataclass(frozen=True)
class QuestionChange:
    should_use: bool
    id: UUID | None = None
    text: str = ""


@dataclass(frozen=True)
class DescriptionResult:
    material: Material
    subject: DescriptionSubject | None = None
    test: DescriptionTest | None = None
    questions: Sequence[DescriptionQuestion] = field(default=())

    @property
    def score(self) -> Score | None:
        if self.test is None or self.test.state != "done":
            return None
        return Score(self.questions, answers_of(self.test.answers))

    @property
    def suggested(self) -> Score | None:
        if self.test is None or self.test.suggestion_state != "ready":
            return None
        return Score(self.questions, answers_of(self.test.suggestion_answers))


class DescriptionService:
    def __init__(
        self, session: AsyncSession, sources: DescriptionSources, runner: DescriptionRunner
    ) -> None:
        self._session = session
        self._sources = sources
        self._runner = runner
        self._repo = DescriptionRepository(session)

    async def skill(self, slug: str, *, test: bool) -> DescriptionResult:
        [found] = await self._group(Group("skill", slug), test=test)
        return found

    async def service(self, name: str, *, test: bool) -> list[DescriptionResult]:
        return await self._group(Group("service", name), test=test)

    async def weak(self) -> list[DescriptionSubject]:
        found = await self._repo.suggested()
        questions = await self._repo.questions([s.subject_uuid for s, _ in found])
        return [
            subject
            for subject, test in found
            if not Score(questions.get(subject.subject_uuid, ()), answers_of(test.answers)).good
        ]

    async def one(self, subject: UUID) -> DescriptionResult:
        row = await self._repo.subject(subject)
        if row is None:
            raise NotFound(t("description.missing"))
        for found in await self._group(Group.of(row.kind, row.grp), test=False):
            if found.subject is not None and found.subject.subject_uuid == subject:
                return found
        raise NotFound(t("description.missing"))

    async def edit_questions(
        self, subject: UUID, changes: Sequence[QuestionChange]
    ) -> DescriptionResult:
        found = await self.one(subject)
        known = {q.question_uuid: q for q in found.questions}
        texts = {q.text for q in found.questions}
        added: dict[str, DescriptionQuestion] = {}
        for change in changes:
            if change.id is not None:
                if change.id not in known:
                    raise NotFound(t("description.questionMissing"))
                known[change.id].should_use = change.should_use
            elif (text := " ".join(change.text.split())) and text not in texts:
                added[text] = DescriptionQuestion(
                    subject_uuid=subject, text=text, should_use=change.should_use, origin="user"
                )
        if added:
            if len(known) + len(added) > QUESTIONS_MAX:
                raise BadRequest(t("description.tooManyQuestions", most=QUESTIONS_MAX))
            self._repo.add(added.values())
            if found.test is not None and found.test.state in ("done", "unavailable"):
                _queue(found.test)
        return await self._changed(found)

    async def suggest(self, subject: UUID) -> DescriptionResult:
        found = await self.one(subject)
        if (test := found.test) is None:
            raise NotFound(t("description.missing"))
        if test.suggestion_state != "wanted":
            test.suggestion_state, test.suggestion, test.suggestion_answers = "wanted", None, {}
            test.problem = None
        if test.state == "unavailable":
            _queue(test)
        return await self._changed(found)

    async def dismiss(self, subject: UUID) -> DescriptionResult:
        found = await self.one(subject)
        if found.test is not None and found.test.suggestion_state in ("ready", "no_better"):
            test = found.test
            test.suggestion_state, test.suggestion, test.suggestion_answers = "dismissed", None, {}
        return await self._changed(found)

    async def _changed(self, found: DescriptionResult) -> DescriptionResult:
        await self._session.commit()
        assert found.subject is not None
        group = Group.of(found.subject.kind, found.subject.grp)
        self._runner.kick(TenantScope.require(), group)
        questions = await self._repo.questions([found.subject.subject_uuid])
        return DescriptionResult(
            found.material, found.subject, found.test, questions[found.subject.subject_uuid]
        )

    async def _group(self, group: Group, *, test: bool) -> list[DescriptionResult]:
        if group.family == "skill":
            materials = [await self._sources.skill(group.name)]
        else:
            materials = await self._sources.service(group.name)
        if test:
            await self._ensure(group, materials)
        subjects = await self._repo.subjects(group)
        mine = [(one, subjects.get(key_of(one))) for one in materials]
        uuids = [s.subject_uuid for _, s in mine if s is not None]
        tests = {(x.subject_uuid, x.description_hash): x for x in await self._repo.tests_of(uuids)}
        questions = await self._repo.questions(uuids)
        return [
            DescriptionResult(
                one,
                subject,
                tests.get((subject.subject_uuid, one.digest)) if subject is not None else None,
                questions.get(subject.subject_uuid, ()) if subject is not None else (),
            )
            for one, subject in mine
        ]

    async def _ensure(self, group: Group, materials: Sequence[Material]) -> None:
        subjects = await self._repo.register(group, materials)
        before = await self._repo.tests_of([s.subject_uuid for s in subjects.values()])
        known = {(x.subject_uuid, x.description_hash): x for x in before}
        new: list[dict[str, Any]] = []
        waiting = False
        for one in materials:
            subject = subjects[key_of(one)].subject_uuid
            test = known.get((subject, one.digest))
            if test is None:
                tried = [x for x in before if x.subject_uuid == subject]
                new.append(_first(subject, one, tried))
                waiting = waiting or new[-1]["state"] == "queued"
                continue
            if test.state == "unavailable":
                _queue(test)
            waiting = waiting or test.state != "done" or test.suggestion_state == "wanted"
        await self._repo.enqueue(new)
        await self._session.commit()
        if waiting:
            self._runner.kick(TenantScope.require(), group)


def answers_of(raw: Mapping[str, Any]) -> dict[str, Answer]:
    return {key: Answer.load(one) for key, one in raw.items()}


def _queue(test: DescriptionTest) -> None:
    test.state, test.problem = "queued", None


def _first(subject: UUID, one: Material, tried: Sequence[DescriptionTest]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "subject_uuid": subject,
        "description_hash": one.digest,
        "material": one.dump(),
        "state": "queued",
        "answers": {},
        "suggestion_answers": {},
    }
    for test in tried:
        said = test.suggestion if test.suggestion_state == "ready" else None
        if said is not None and one.saying(said).digest == one.digest:
            return {**row, "state": "done", "answers": test.suggestion_answers}
    return row
