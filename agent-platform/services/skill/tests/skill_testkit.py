from __future__ import annotations

import asyncio
import io
import json
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import UUID

from atlas_skill.access.control import Principal
from atlas_skill.check.package import RawPackage
from atlas_skill.check.report import CheckReport
from atlas_skill.check.reviewer import ModelPort, ModelReviewer, ModelUnavailable
from atlas_skill.check.service import PackageCheck, SafetyCheck
from atlas_skill.db.models import SkillVersion
from atlas_skill.db.session import get_sessionmaker
from atlas_skill.drafts.runner import CheckRunner
from atlas_skill.drafts.service import DraftService


def skill_files(
    name: str = "demo",
    description: str = "演示技能：用于测试发布流程。不用于真实任务。",
    *,
    extra: dict[str, bytes] | None = None,
    body: str = "# Demo\n\n按步骤做事。\n",
) -> dict[str, bytes]:
    files = {
        "SKILL.md": f"---\nname: {name}\ndescription: {description}\n---\n\n{body}".encode(),
    }
    files.update(extra or {})
    return files


def make_zip(files: dict[str, bytes], *, root: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for path, data in files.items():
            archive.writestr(f"{root}/{path}" if root else path, data)
    return buf.getvalue()


def write_dir(tmp: Path, files: dict[str, bytes]) -> Path:
    for path, data in files.items():
        target = tmp / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return tmp


TEST_TENANT = "00000000-0000-0000-0000-00000000000a"
OTHER_TENANT = "00000000-0000-0000-0000-00000000000b"
OPS_KEY = "test-ops-key"


def ops_signed(request: Any) -> Any:
    from uuid import uuid4

    from atlas_opsapi import OperatorStamp, sign

    raw = request.read()
    path = request.url.raw_path.decode()
    stamp = OperatorStamp(operator_name="值班", idempotency_key=uuid4())
    request.headers.update(sign(OPS_KEY.encode(), request.method, path, raw, stamp=stamp))
    return request


ALICE = Principal("alice", frozenset({"skill:upload"}))
CAROL = Principal("carol", frozenset({"skill:upload"}))
BOSS = Principal("boss", frozenset({"skill:upload", "skill:review"}))


class FakeModel:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.says: list[tuple[str, list[dict[str, Any]]]] = []
        self.down: str | None = None
        self.gate: asyncio.Event | None = None

    def answer(self, needle: str, *findings: dict[str, Any]) -> None:
        self.says.append((needle, list(findings)))

    async def ask(self, system: str, user: str) -> str:
        self.asked.append(user)
        if self.gate is not None:
            await self.gate.wait()
        if self.down is not None:
            raise ModelUnavailable(self.down)  # type: ignore[arg-type]
        found = [one for needle, each in self.says if needle in user for one in each]
        return json.dumps({"findings": found}, ensure_ascii=False)


def runner_of(storage: Any, model: ModelPort) -> CheckRunner:
    return CheckRunner(get_sessionmaker(), lambda: storage, SafetyCheck(ModelReviewer(model)))


class Desk:
    def __init__(self, storage: Any, settings: Any, model: ModelPort | None = None) -> None:
        self.storage, self.settings = storage, settings
        self.model = model or FakeModel()
        self.runner = runner_of(storage, self.model)

    @asynccontextmanager
    async def drafts(self, who: Principal = ALICE) -> AsyncIterator[DraftService]:
        async with get_sessionmaker()() as session:
            drafts = DraftService(
                session=session, storage=self.storage, settings=self.settings, who=who
            )
            yield drafts
            await drafts.commit()

    async def upload(
        self, files: dict[str, bytes], who: Principal = ALICE, *, check: bool = True
    ) -> UUID:
        async with self.drafts(who) as drafts:
            draft = await drafts.upload(RawPackage(files=files))
        if check:
            await self.runner.run(draft.uuid)
        return draft.uuid

    async def check(self, slug: str = "demo") -> None:
        async with self.drafts(BOSS) as drafts:
            draft = await drafts._find(slug)
        await self.runner.run(draft.uuid)

    async def stage(self, slug: str = "demo") -> str:
        async with self.drafts(BOSS) as drafts:
            return (await drafts.stage(await drafts._find(slug))).value

    async def report(self, slug: str = "demo") -> CheckReport:
        async with self.drafts(BOSS) as drafts:
            return await drafts.report(await drafts._find(slug))

    async def release(self, files: dict[str, bytes], who: Principal = ALICE) -> SkillVersion:
        await self.upload(files, who)
        slug = PackageCheck.parse(RawPackage(files=files), description_max=1024).slug
        async with self.drafts(who) as drafts:
            return await drafts.publish(slug)
