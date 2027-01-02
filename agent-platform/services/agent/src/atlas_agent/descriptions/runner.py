from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions, transaction
from atlas_tenancy import SystemReason, TenantScope

from ..capability.candidates import Candidates
from ..capability.keywords import KeywordIndex
from ..capability.selector import picks_of
from ..db.models import DescriptionProblem, DescriptionQuestion, DescriptionTest
from ..i18n import t
from ..outbound import use_identity
from .company import CompanyCandidates
from .exam import Exam, Score
from .material import Answer, Material, Overlay
from .model import CompanyModel, ModelDesk, ModelNotReady
from .repository import DescriptionRepository, Group
from .writer import (
    TOOLS_AT_ONCE,
    BadWriting,
    DescriptionWriter,
    Mistake,
    Neighbor,
)

__all__ = ["DescriptionJob", "DescriptionRunner"]

logger = logging.getLogger(__name__)

SWEEP_EVERY_S = 60.0
_SWEEP_MAX = 200
_GROUPS_AT_ONCE = 3
_REWRITES = 2
_NEIGHBORS = 5
_BORROWED = 4


class DescriptionRunner:
    def __init__(self, sessions: Sessions, company: CompanyCandidates, model: CompanyModel) -> None:
        self._sessions = sessions
        self._company = company
        self._model = model
        self._slots = asyncio.Semaphore(_GROUPS_AT_ONCE)
        self._running: dict[tuple[UUID, Group], asyncio.Task[None]] = {}

    def kick(self, tenant: UUID, group: Group) -> None:
        key = (tenant, group)
        task = asyncio.create_task(self._guarded(tenant, group, self._running.get(key)))
        self._running[key] = task
        task.add_done_callback(lambda done: self._finished(key, done))

    def _finished(self, key: tuple[UUID, Group], task: asyncio.Task[None]) -> None:
        if self._running.get(key) is task:
            del self._running[key]

    async def _guarded(self, tenant: UUID, group: Group, before: asyncio.Task[None] | None) -> None:
        if before is not None:
            await asyncio.wait([before])
        use_identity(None)
        async with self._slots:
            try:
                with TenantScope.enter(tenant):
                    await self.run(group)
            except Exception:
                logger.exception("描述测试 %s 没有做完，稍后由巡检接着做", group)

    async def sweep(self) -> None:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                waiting = await DescriptionRepository(session).waiting(_SWEEP_MAX)
        for tenant, group in waiting:
            if (tenant, group) not in self._running:
                self.kick(tenant, group)

    async def settle(self) -> None:
        while self._running:
            await asyncio.wait(list(self._running.values()))

    async def aclose(self) -> None:
        tasks = list(self._running.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def run(self, group: Group) -> None:
        # 逐个：做完认领到的，再看这期间有没有排上新的
        while tests := await self._claim(group):
            await self._work(group, tests)

    async def _claim(self, group: Group) -> Sequence[DescriptionTest]:
        async with transaction(self._sessions) as session:
            return await DescriptionRepository(session).claim(group)

    async def _work(self, group: Group, tests: Sequence[DescriptionTest]) -> None:
        mine = [test.test_uuid for test in tests]
        try:
            desk = await self._model.open()
            overlay = await self._company.overlay()
            await _Round(self._sessions, desk, overlay).run(group, tests)
        except ModelNotReady as exc:
            await self._give_up(mine, exc.problem)
        except Exception:
            logger.warning("描述测试 %s 停在半路：模型或目录不可用", group, exc_info=True)
            await self._give_up(mine, "unavailable")
        except BaseException:
            await self._release(mine)
            raise

    async def _give_up(self, tests: Sequence[UUID], problem: DescriptionProblem) -> None:
        async with transaction(self._sessions) as session:
            for test in await DescriptionRepository(session).locked(tests):
                finished = test.state == "done" and test.suggestion_state != "wanted"
                test.claimed_at = None
                if finished:
                    continue
                test.problem = problem
                if test.state != "done":
                    test.state = "unavailable"
                if test.suggestion_state == "wanted":
                    test.suggestion_state = "none"

    async def _release(self, tests: Sequence[UUID]) -> None:
        async with transaction(self._sessions) as session:
            for test in await DescriptionRepository(session).locked(tests):
                test.claimed_at = None


@dataclass(eq=False)
class _Sheet:
    test: UUID
    subject: UUID
    material: Material
    answers: dict[str, Answer]
    wants: bool
    questions: list[DescriptionQuestion] = field(default_factory=list)
    said: str = ""
    trial: dict[str, Answer] = field(default_factory=dict)

    @property
    def score(self) -> Score:
        return Score(self.questions, self.answers)

    def mistakes(self, score: Score) -> list[Mistake]:
        return [Mistake(q.text, q.should_use, score.of(q).picked) for q in score.wrong[::2]]


@dataclass(frozen=True)
class _Paper:
    materials: tuple[Material, ...]
    sheets: list[_Sheet]
    subjects: Mapping[UUID, Material]


class _Round:
    def __init__(self, sessions: Sessions, desk: ModelDesk, overlay: Overlay) -> None:
        self._sessions = sessions
        self._desk = desk
        self._overlay = overlay
        self._writer = DescriptionWriter(desk.write)

    async def run(self, group: Group, tests: Sequence[DescriptionTest]) -> None:
        # 逐个：一张卷子是一份候选名单，技能的每一段描述各考各的
        for paper in await self._papers(group, tests):
            await self._set_questions(paper)
            await self._sit(paper)
            await self._suggest(paper)

    async def _papers(self, group: Group, tests: Sequence[DescriptionTest]) -> list[_Paper]:
        sheets = [
            _Sheet(
                test=x.test_uuid,
                subject=x.subject_uuid,
                material=Material.load(x.material),
                answers={key: Answer.load(one) for key, one in x.answers.items()},
                wants=x.suggestion_state == "wanted",
            )
            for x in tests
        ]
        if group.family == "skill":
            return [_Paper((s.material,), [s], {s.subject: s.material}) for s in sheets]
        async with transaction(self._sessions) as session:
            repo = DescriptionRepository(session)
            current = await repo.current((await repo.subjects(group)).values())
            live = {test.test_uuid for test in current.values()}
            await repo.drop([s.test for s in sheets if s.test not in live])
            now = {subject: Material.load(test.material) for subject, test in current.items()}
        kept = [s for s in sheets if s.test in live]
        return [_Paper(tuple(now.values()), kept, now)] if kept else []

    async def _set_questions(self, paper: _Paper) -> None:
        subjects = list(paper.subjects)
        async with self._sessions() as session:
            known = await DescriptionRepository(session).questions(subjects)
        todo = [s for s in paper.sheets if not any(q.origin == "system" for q in known[s.subject])]
        written = await self._write_questions(paper, todo)
        own = {
            subject: [q.text for q in known[subject] if q.origin == "system" and q.should_use]
            for subject in subjects
            if paper.subjects[subject].kind == "tool"
        }
        own |= {s.subject: [q.text for q in written[s.subject]] for s in todo if s.subject in own}
        rows = [q for s in todo for q in written[s.subject]]
        for sheet in paper.sheets:
            if sheet.subject in own and not any(
                q.origin == "sibling" for q in known[sheet.subject]
            ):
                others = {k: texts for k, texts in own.items() if k != sheet.subject}
                rows.extend(
                    _question(sheet.subject, text, should_use=False, origin="sibling")
                    for text in _borrow(sheet.material, others)
                )
        async with transaction(self._sessions) as session:
            repo = DescriptionRepository(session)
            repo.add(rows)
            await session.flush()
            known = await repo.questions([s.subject for s in paper.sheets])
        for sheet in paper.sheets:
            sheet.questions = known[sheet.subject]

    async def _write_questions(
        self, paper: _Paper, sheets: Sequence[_Sheet]
    ) -> dict[UUID, list[DescriptionQuestion]]:
        tools = [s for s in sheets if s.material.kind == "tool"]
        chunks = [tools[i : i + TOOLS_AT_ONCE] for i in range(0, len(tools), TOOLS_AT_ONCE)]
        out: dict[UUID, list[DescriptionQuestion]] = {}

        async def some(chunk: Sequence[_Sheet]) -> None:
            found = await self._writer.tool_questions([s.material for s in chunk])
            for s in chunk:
                out[s.subject] = [_question(s.subject, x) for x in found[s.material.target]]

        async def alone(sheet: _Sheet) -> None:
            candidates = self._overlay.wearing(paper.materials)
            made = await self._writer.questions(
                sheet.material, _neighbors(sheet.material, candidates)
            )
            out[sheet.subject] = [
                *(_question(sheet.subject, x) for x in made.own),
                *(_question(sheet.subject, x, should_use=False) for x in made.near),
            ]

        others = [s for s in sheets if s.material.kind != "tool"]
        # 逐个：一批工具、一个技能各问一次大模型
        await asyncio.gather(*(some(c) for c in chunks), *(alone(s) for s in others))
        return out

    async def _sit(self, paper: _Paper) -> None:
        exam = Exam(self._desk.ask, self._overlay.wearing(paper.materials))
        async for _ in self._answers(exam, paper.sheets, lambda s: s.answers):
            await self._save(paper.sheets, _keep_answers)
        await self._save(paper.sheets, _finish)

    async def _suggest(self, paper: _Paper) -> None:
        wants = [s for s in paper.sheets if s.wants]
        if not wants:
            return
        about = {
            pick.label: pick.about
            for pick in picks_of(self._overlay.wearing(paper.materials)).values()
        }
        before: dict[UUID, tuple[str, list[Mistake]]] = {}
        # 逐个：第一次写得没有更好，才再写一次
        for _ in range(_REWRITES):
            trying = await self._rewrite(wants, about, before)
            await self._try(paper, trying)
            better: list[_Sheet] = []
            for sheet in trying:
                score = Score(sheet.questions, sheet.trial)
                if score.better_than(sheet.score):
                    better.append(sheet)
                else:
                    before[sheet.test] = (sheet.said, sheet.mistakes(score))
            await self._save(better, _recommend)
            wants = [s for s in wants if s not in better]
            if not wants:
                return
        await self._save(wants, _no_better)

    async def _try(self, paper: _Paper, sheets: Sequence[_Sheet]) -> None:
        await self._save(sheets, _keep_trial)
        worn = {**paper.subjects, **{s.subject: s.material.saying(s.said) for s in sheets}}
        exam = Exam(self._desk.ask, self._overlay.wearing(tuple(worn.values())))
        async for _ in self._answers(exam, sheets, lambda s: s.trial):
            await self._save(sheets, _keep_trial)

    async def _rewrite(
        self,
        sheets: Sequence[_Sheet],
        about: Mapping[str, str],
        before: Mapping[UUID, tuple[str, list[Mistake]]],
    ) -> list[_Sheet]:
        async def one(sheet: _Sheet) -> bool:
            score = sheet.score
            names = Counter(
                label for q in score.wrong if q.should_use for label in score.of(q).picked
            )
            rivals = [Neighbor(x, about[x]) for x, _ in names.most_common(_NEIGHBORS) if x in about]
            try:
                sheet.said = await self._writer.rewrite(
                    sheet.material, sheet.mistakes(score), rivals, before=before.get(sheet.test)
                )
            except BadWriting as exc:
                logger.info("描述建议没有写成：%s", exc)
                return False
            sheet.trial = {}
            return True

        # 逐个：每段描述各写各的，问一次大模型
        written = await asyncio.gather(*(one(s) for s in sheets))
        return [s for s, done in zip(sheets, written, strict=True) if done]

    @staticmethod
    async def _answers(
        exam: Exam, sheets: Sequence[_Sheet], into: Callable[[_Sheet], dict[str, Answer]]
    ) -> AsyncIterator[None]:
        texts = dict.fromkeys(
            q.text for s in sheets for q in s.questions if str(q.question_uuid) not in into(s)
        )
        async for said in exam.ask(texts):
            for sheet in sheets:
                answers = into(sheet)
                for q in sheet.questions:
                    if q.text in said:
                        answers[str(q.question_uuid)] = sheet.material.grade(said[q.text])
            yield

    async def _save(
        self, sheets: Sequence[_Sheet], change: Callable[[DescriptionTest, _Sheet], None]
    ) -> None:
        by_test = {s.test: s for s in sheets}
        async with transaction(self._sessions) as session:
            for test in await DescriptionRepository(session).locked(by_test):
                test.claimed_at = utcnow()
                change(test, by_test[test.test_uuid])


def _question(
    subject: UUID, text: str, *, should_use: bool = True, origin: str = "system"
) -> DescriptionQuestion:
    return DescriptionQuestion(
        subject_uuid=subject, text=text, should_use=should_use, origin=origin
    )


def _neighbors(one: Material, candidates: Candidates) -> list[Neighbor]:
    rows = [(s.label, s.about) for s in candidates.skills if s.slug != one.target]
    if one.kind == "skill" or len({x.server for x in candidates.tools}) > 1:
        rows.extend(
            (f"{x.title} · {x.name}", x.about) for x in candidates.tools if x.server != one.group
        )
    near = KeywordIndex(rows).ranked(f"{one.name} {one.told}")[:_NEIGHBORS]
    return [Neighbor(*rows[index]) for index, _, _ in near]


def _borrow(one: Material, others: Mapping[UUID, Sequence[str]]) -> list[str]:
    rows = [(sibling, text) for sibling, texts in others.items() for text in texts]
    near = [i for i, _, _ in KeywordIndex([(x, "") for _, x in rows]).ranked(one.told)]
    order = dict.fromkeys([*near, *range(len(rows))])
    turn: Counter[UUID] = Counter()
    turns: list[tuple[int, int]] = []
    for index in order:
        sibling = rows[index][0]
        turns.append((turn[sibling], index))
        turn[sibling] += 1
    turns.sort(key=lambda pair: pair[0])
    return list(dict.fromkeys(rows[index][1] for _, index in turns))[:_BORROWED]


def _dump(answers: Mapping[str, Answer]) -> dict[str, object]:
    return {key: one.dump() for key, one in answers.items()}


def _keep_answers(test: DescriptionTest, sheet: _Sheet) -> None:
    test.state, test.answers = "running", _dump(sheet.answers)


def _finish(test: DescriptionTest, sheet: _Sheet) -> None:
    test.state, test.problem, test.answers = "done", None, _dump(sheet.answers)
    if test.suggestion_state == "none" and not sheet.score.good:
        test.suggestion_state = "wanted"
    sheet.wants = test.suggestion_state == "wanted"
    if not sheet.wants:
        test.claimed_at = None


def _keep_trial(test: DescriptionTest, sheet: _Sheet) -> None:
    test.suggestion, test.suggestion_answers = sheet.said, _dump(sheet.trial)


def _recommend(test: DescriptionTest, _sheet: _Sheet) -> None:
    test.suggestion_state, test.claimed_at = "ready", None


def _no_better(test: DescriptionTest, _sheet: _Sheet) -> None:
    test.suggestion_state, test.claimed_at = "no_better", None
    test.suggestion, test.suggestion_answers = None, {}


class DescriptionJob(Job):
    type = "agent.descriptions"
    description = t("job.descriptions")

    def __init__(self, runner: DescriptionRunner) -> None:
        self._runner = runner

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._runner.sweep()
