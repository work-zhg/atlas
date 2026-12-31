from __future__ import annotations

from functools import cache
from importlib import resources
from typing import Any

import yaml
from atlas_base import SOURCE_LOCALE
from pydantic import BaseModel, ConfigDict, Field

from .rules import NoticeRules
from .timing import AnyRule

__all__ = ["TaskTemplate", "TemplateWords", "task_templates"]


class TemplateWords(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    group: str
    name: str
    description: str
    task_name: str
    instructions: str


class TaskTemplate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    order: int
    time: AnyRule
    notice: NoticeRules = Field(default_factory=NoticeRules)
    acts_for_me: bool = False
    words: dict[str, TemplateWords]

    def said(self, locale: str) -> TemplateWords:
        return self.words.get(locale) or self.words[SOURCE_LOCALE]


@cache
def task_templates() -> tuple[TaskTemplate, ...]:
    files = (f for f in _folder().iterdir() if f.name.endswith(".yaml"))
    found = [_read(f.name.removesuffix(".yaml"), f.read_text(encoding="utf-8")) for f in files]
    return tuple(sorted(found, key=lambda template: template.order))


def _folder() -> Any:
    return resources.files("atlas_agent.schedules").joinpath("templates")


def _read(name: str, text: str) -> TaskTemplate:
    raw = yaml.safe_load(text)
    said = {key: raw.pop(key) for key in list(raw) if "-" in key}
    return TaskTemplate.model_validate({**raw, "id": name, "words": said})
