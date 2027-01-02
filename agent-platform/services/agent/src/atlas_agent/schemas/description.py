from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Literal
from uuid import UUID

from atlas_servicekit import Said
from pydantic import BaseModel, Field, model_validator

from ..capability.selector import ABOUT_CHARS
from ..db.models import (
    DescriptionKind,
    DescriptionProblem,
    DescriptionQuestion,
    DescriptionState,
    DescriptionSubject,
    DescriptionTest,
    SuggestionState,
)
from ..descriptions import DescriptionResult, QuestionChange
from ..descriptions.exam import Score, is_right
from ..descriptions.service import QUESTIONS_MAX, answers_of
from ..i18n import t


class AnswerOut(BaseModel):
    used: bool = Field(description="选中了它")
    right: bool = Field(description="该用时选中、不该用时没选")
    picked: list[str] = Field(description="选中了哪些，空 = 一个也没选")


class QuestionOut(BaseModel):
    id: UUID
    text: str
    should_use: bool
    current: AnswerOut | None = Field(default=None, description="现在的描述试出来的；空 = 还没试")
    suggested: AnswerOut | None = Field(default=None, description="建议的描述试出来的")


class ScoreOut(BaseModel):
    total: int
    wrong: int
    good: bool = Field(description="答对九成以上")


class DescriptionProgressOut(BaseModel):
    step: Literal["questions", "testing", "suggesting"]
    done: int
    total: int


class DescriptionProblemOut(BaseModel):
    code: DescriptionProblem
    message: Said


class DescriptionSuggestionOut(BaseModel):
    text: str
    score: ScoreOut


class DescriptionOut(BaseModel):
    """一段描述的测试结果。state 为 untested 时还没有排上；questions 只在看单个时给。"""

    id: UUID | None
    kind: DescriptionKind
    name: str
    description: str = Field(description="能改的那一段；工具的是企业补充的适用场景")
    limit: int = Field(default=ABOUT_CHARS, description="挑选时最多读几个字")
    state: DescriptionState | Literal["untested"]
    progress: DescriptionProgressOut | None = None
    problem: DescriptionProblemOut | None = Field(default=None, description="没有测试的原因")
    score: ScoreOut | None = None
    suggestion: DescriptionSuggestionOut | None = None
    suggestion_state: SuggestionState = "none"
    questions: list[QuestionOut] | None = None


class ServiceDescriptionsOut(BaseModel):
    service: DescriptionOut | None = Field(description="启用 2～10 个工具的服务才测它的说明")
    tools: list[DescriptionOut]


class WeakDescriptionsOut(BaseModel):
    """测试结果不好、又写出了更好的。没有测过的不在里面。"""

    skills: list[str]
    services: dict[str, int] = Field(description="服务标识 → 几处，工具和服务说明各算一处")


class QuestionIn(BaseModel):
    """带 id 是改「应该使用」，不带是加一题。"""

    id: UUID | None = None
    text: str = Field(default="", max_length=200)
    should_use: bool = True

    @model_validator(mode="after")
    def _said(self) -> QuestionIn:
        if self.id is None and not self.text.strip():
            raise ValueError(t("description.questionEmpty"))
        return self

    def change(self) -> QuestionChange:
        return QuestionChange(self.should_use, self.id, self.text)


class QuestionsIn(BaseModel):
    questions: list[QuestionIn] = Field(min_length=1, max_length=QUESTIONS_MAX)


def description_out(found: DescriptionResult, *, questions: bool = True) -> DescriptionOut:
    material, test = found.material, found.test
    out = DescriptionOut(
        id=found.subject.subject_uuid if found.subject is not None else None,
        kind=material.kind,
        name=material.name,
        description=material.description,
        state=test.state if test is not None else "untested",
        questions=_questions(found) if questions else None,
    )
    if test is None:
        return out
    out.suggestion_state = test.suggestion_state
    out.score = _score(found.score)
    out.progress = _progress(test, len(found.questions))
    if test.problem is not None:
        out.problem = DescriptionProblemOut(code=test.problem, message=_problem(test.problem))
    better = _score(found.suggested)
    if better is not None and test.suggestion is not None:
        out.suggestion = DescriptionSuggestionOut(text=test.suggestion, score=better)
    return out


def service_out(found: list[DescriptionResult]) -> ServiceDescriptionsOut:
    rows = [description_out(one, questions=False) for one in found]
    return ServiceDescriptionsOut(
        service=next((row for row in rows if row.kind == "service"), None),
        tools=[row for row in rows if row.kind == "tool"],
    )


def weak_out(subjects: Iterable[DescriptionSubject]) -> WeakDescriptionsOut:
    found = [(subject.kind, subject.grp) for subject in subjects]
    return WeakDescriptionsOut(
        skills=[name for kind, name in found if kind == "skill"],
        services=dict(Counter(name for kind, name in found if kind != "skill")),
    )


def _score(score: Score | None) -> ScoreOut | None:
    if score is None:
        return None
    return ScoreOut(total=score.total, wrong=len(score.wrong), good=score.good)


def _problem(code: DescriptionProblem) -> str:
    if code == "not_configured":
        return t("description.notConfigured")
    return t("description.modelDown")


def _progress(test: DescriptionTest, total: int) -> DescriptionProgressOut | None:
    if test.state in ("queued", "running"):
        step: Literal["questions", "testing"] = "testing" if total else "questions"
        return DescriptionProgressOut(step=step, done=len(test.answers), total=total)
    if test.state == "done" and test.suggestion_state == "wanted":
        done = len(test.suggestion_answers)
        return DescriptionProgressOut(step="suggesting", done=done, total=total)
    return None


def _questions(found: DescriptionResult) -> list[QuestionOut]:
    test = found.test
    now = answers_of(test.answers) if test is not None else {}
    ready = test is not None and test.suggestion_state == "ready"
    then = answers_of(test.suggestion_answers) if test is not None and ready else {}

    def answer(q: DescriptionQuestion, answers: dict) -> AnswerOut | None:
        one = answers.get(str(q.question_uuid))
        if one is None:
            return None
        return AnswerOut(used=one.used, right=is_right(q, one), picked=list(one.picked))

    return [
        QuestionOut(
            id=q.question_uuid,
            text=q.text,
            should_use=q.should_use,
            current=answer(q, now),
            suggested=answer(q, then),
        )
        for q in found.questions
    ]
