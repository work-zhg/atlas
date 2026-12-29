from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

from atlas_engine.contracts import InvalidSpec
from atlas_engine.contracts.spec import AgentSpec, SandboxSpec, SkillRefSpec
from atlas_engine.runtime.tool_registry import BASH_TOOL

from ..i18n import t
from .login import BrowserNotConfigured

if TYPE_CHECKING:
    from ..settings import Settings

__all__ = [
    "BrowserConfig",
    "BrowserPlan",
    "SkillPick",
    "browser_hint",
    "check_browser",
    "parse_skill_ref",
]

_SLUG = re.compile(r"^[a-z][a-z0-9-]{0,62}$")


@dataclass(frozen=True)
class SkillPick:
    slug: str
    version: int | None = None


def parse_skill_ref(raw: str) -> SkillPick | None:
    raw = raw.strip()
    if not raw:
        return None
    slug, sep, version = raw.partition("@")
    if not _SLUG.match(slug) or (sep and not version.isdigit()):
        raise ValueError(t("browser.badSkill", raw=repr(raw)))
    return SkillPick(slug=slug, version=int(version) if sep else None)


@dataclass(frozen=True)
class BrowserConfig:
    sandbox_image: str = ""
    cli_image: str = ""
    skill: SkillRefSpec | None = None
    computer_use_skill: SkillRefSpec | None = None


@dataclass(frozen=True)
class BrowserPlan:
    runtime: Literal["native", "cli", "device"]
    image: str
    skill: SkillRefSpec | None
    computer_use_skill: SkillRefSpec | None = None

    @classmethod
    def of(cls, spec: AgentSpec, config: BrowserConfig) -> BrowserPlan | None:
        if not spec.browser:
            return None
        if spec.kind == "cli" and spec.cli is not None and spec.cli.on_device:
            return cls(runtime="device", image="", skill=None)
        runtime: Literal["native", "cli"] = "cli" if spec.kind == "cli" else "native"
        image = config.cli_image if runtime == "cli" else config.sandbox_image
        if not image:
            raise BrowserNotConfigured(
                t("browser.noCliImage") if runtime == "cli" else t("browser.noSandboxImage")
            )
        return cls(
            runtime=runtime,
            image=image,
            skill=config.skill,
            computer_use_skill=config.computer_use_skill,
        )

    def sandbox(self, spec: SandboxSpec) -> SandboxSpec:
        return replace(spec, image=self.image, browser=True)

    def skills(
        self, skills: tuple[SkillRefSpec, ...], *, vision: bool = False
    ) -> tuple[SkillRefSpec, ...]:
        extra = [self.skill, self.computer_use_skill if vision else None]
        out = list(skills)
        for skill in extra:
            if skill is not None and all(s.slug != skill.slug for s in out):
                out.append(skill)
        return tuple(out)


_HINT = """## 浏览器
你可以用 Shell 里的 browser 命令操作一个浏览器（{where}）。{ways}
遇到登录、验证码、扫码，调用 request_takeover 请用户接管，不要自己输密码。
下载的文件用 browser downloads 看（完成没有、卡住没有；--wait 等它下完），不用自己去找。"""


def browser_hint(plan: BrowserPlan, *, vision: bool) -> str:
    where = "在用户自己的电脑上" if plan.runtime == "device" else "在平台的沙箱里"
    if vision:
        ways = (
            "这次两种操作方式都能用：快照（技能 browser，读页面清单、按编号点，普通网页用它）和 "
            "computer use（技能 browser-computer-use，看截图、用系统键鼠）。会检测自动化的网站"
            "（如 zhipin.com）只用 computer use，从头到尾别用快照的命令。"
        )
    else:
        ways = (
            "这次只能用快照方式（技能 browser）：当前模型不能看图，不要用 browser look 这类 "
            "computer use 命令。"
        )
    return _HINT.format(where=where, ways=ways)


def check_browser(spec: AgentSpec, settings: Settings) -> None:
    if not spec.browser:
        return
    if spec.kind == "cli" and spec.cli is not None and spec.cli.on_device:
        if not settings.device_gateway_url:
            raise InvalidSpec(t("browser.localNoGateway"))
        return
    if not settings.browser_state_keys or not settings.browser_view_secret.get_secret_value():
        raise InvalidSpec(t("browser.disabledNoKeys"))
    if spec.kind == "cli":
        cli = spec.cli
        if cli is not None and cli.image and cli.image != settings.cli_default_image:
            raise InvalidSpec(
                t("browser.customCliImage"),
                image=cli.image,
            )
        return
    if BASH_TOOL not in spec.tool_names:
        raise InvalidSpec(t("browser.needsShell"))
    if spec.sandbox.image:
        raise InvalidSpec(
            t("browser.customSandboxImage"),
            image=spec.sandbox.image,
        )
    if spec.sandbox.profile == "bench":
        raise InvalidSpec(t("browser.notInBench"))
