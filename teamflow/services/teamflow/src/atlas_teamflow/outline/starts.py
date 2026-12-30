from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, TypedDict

from ..access import Action
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..process.models import Process
from ..process.service import ProcessService
from ..process.status import ProcessStatus
from ..projects.models import Project
from ..projects.service import BoundTemplate, ProjectService
from ..structure import FlowStructure
from ..teams.members import TeamMember
from ..teams.service import TeamService
from .links import Links
from .projects import people_named
from .reach import Reach

__all__ = ["FlowStartedOut", "FlowStarts"]


class FirstStepOut(TypedDict):
    """第一步：要由 members 里的人在流程页点「开始」。"""

    step: str
    role: str
    members: list[str]


class FlowStartedOut(TypedDict):
    """发起的流程。already 表示这段对话里已经发起过，返回的是原来那一条。"""

    code: str
    title: str
    already: bool
    status: ProcessStatus
    first_steps: list[FirstStepOut]
    upload_after_start: list[str]
    link: str | None


class FlowStarts:
    def __init__(
        self,
        reach: Reach,
        links: Links,
        teams: TeamService,
        projects: ProjectService,
        process: ProcessService,
    ) -> None:
        self._reach = reach
        self._links = links
        self._teams = teams
        self._projects = projects
        self._process = process

    async def start(
        self,
        project_ref: str,
        template_name: str,
        title: str,
        form: Mapping[str, Any],
        *,
        team_name: str | None = None,
        thread: str | None = None,
    ) -> FlowStartedOut:
        team = await self._reach.team(team_name) if team_name else None
        project = await self._reach.project(project_ref, team)
        await self._reach.require(Action.PROCESS_RUN, project.team_uuid)
        template = await self._reach.template(template_name)
        if thread:
            before = await self._process.started_from(thread, project.uuid, template.uuid, title)
            if before is not None:
                return await self._started(before, already=True)
        bound = await self._projects.bound(project.uuid)
        mine = next((b for b in bound if b.template.uuid == template.uuid), None)
        if mine is None:
            raise NotFound("BINDING_NOT_FOUND", t("outline.notUsed", template=template.name))
        await self._check_ready(project, mine)
        people = await self._teams.members(project.team_uuid)
        structure = mine.version.structure if mine.version else {}
        values = _with_accounts(FlowStructure(structure), form, people)
        actor = self._reach.who.uid
        if thread is None:
            proc = await self._process.start(
                project.uuid, template.uuid, title, actor=actor, form=values
            )
            return await self._started(proc, already=False)
        proc, already = await self._process.start_once(
            project.uuid, template.uuid, title, actor=actor, form=values, thread=thread
        )
        return await self._started(proc, already=already)

    async def _check_ready(self, project: Project, b: BoundTemplate) -> None:
        if b.readiness.ok:
            return
        roles = (b.version.structure.get("roles") if b.version else None) or {}
        lacking = [
            t("outline.lacksAgent", role=roles.get(key, key))
            if what == "no_agent"
            else t("outline.lacksMember", role=roles.get(key, key))
            for key, what in b.readiness.missing
            if what != "not_published"
        ]
        if not lacking:
            raise Conflict("TEMPLATE_NOT_READY", t("project.notPublished"))
        raise Conflict(
            "TEMPLATE_NOT_READY",
            t("outline.notReady", project=project.name, missing=lacking),
        )

    async def _started(self, proc: Process, *, already: bool) -> FlowStartedOut:
        structure = await self._process.structure_of(proc)
        flow = FlowStructure(structure)
        table = await self._process.roles(proc)
        names = {m.uid: m.name for m in await self._teams.members(proc.team_uuid)}
        first: list[FirstStepOut] = []
        for nid in flow.roots():
            node = structure["nodes"][nid]
            role = node["exec_role"]
            first.append(
                {
                    "step": node["name"],
                    "role": structure["roles"].get(role, role),
                    "members": [names[u] for u in table.members.get(role, []) if u in names],
                }
            )
        return {
            "code": f"F-{proc.no}",
            "title": proc.title,
            "already": already,
            "status": ProcessStatus(proc.status),
            "first_steps": first,
            "upload_after_start": [f.label for f in flow.form.fields if f.type == "file"],
            "link": self._links.flow(proc.uuid),
        }


def _with_accounts(
    flow: FlowStructure, form: Mapping[str, Any], people: Sequence[TeamMember]
) -> dict[str, Any]:
    out = dict(form)
    for f in flow.form.fields:
        if f.type != "member" or f.label not in out:
            continue
        given = out[f.label]
        names = [str(x) for x in (given if isinstance(given, list) else [given]) if x]
        accounts = [_account(name, people) for name in names]
        out[f.label] = accounts if isinstance(given, list) else next(iter(accounts), None)
    return out


def _account(name: str, people: Sequence[TeamMember]) -> str:
    found = people_named(people, name)
    if len(found) > 1:
        accounts = [m.account for m in found]
        raise Invalid("ASSIGNEES_UNCLEAR", t("outline.manyPeople", name=name, accounts=accounts))
    return found[0].account if found else name
