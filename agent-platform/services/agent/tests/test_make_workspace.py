from __future__ import annotations

import io
from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

import boto3
import pytest
from atlas_agent.providers.filesystem import PathEscape, make_s3_client, make_workspace
from atlas_agent.settings import Settings
from botocore.awsrequest import AWSResponse
from moto import mock_aws

BUCKET = "atlas-make-workspace"
_SKILL = ("demo-skill", 1)
_SKILL_DIR = f"/data/skills/{_SKILL[0]}/{_SKILL[1]}"


class _Empty(io.BytesIO):
    def stream(self) -> Iterator[bytes]:
        yield b""


@pytest.fixture
def workspaces() -> Iterator[Callable[..., Any]]:
    settings = Settings(_env_file=None, oss_bucket=BUCKET)

    def _make(thread_id: str, *, workspace_dir: str | None = None) -> Any:
        workspace = make_workspace(
            settings, "test-user", thread_id, workspace_dir or f"test/{thread_id}", skills=[_SKILL]
        )
        assert workspace is not None
        return workspace

    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
        yield _make


@pytest.fixture
def fs(workspaces: Callable[..., Any]) -> Any:
    return workspaces(f"test-{uuid4()}")


async def _keys_under(workspace: Any, prefix: str) -> list[str]:
    return sorted((await workspace.asearch(prefix)).keys)


def test_uploads_carry_no_checksum_headers() -> None:
    settings = Settings(
        _env_file=None,
        oss_endpoint="https://storage.test",
        oss_bucket=BUCKET,
        oss_access_key_id="id",
        oss_access_key_secret="secret",
        oss_region="auto",
        oss_addressing_style="path",
    )
    client = make_s3_client(settings)
    sent: list[Any] = []

    def intercept(request: Any, **_: Any) -> AWSResponse:
        sent.append(request)
        return AWSResponse(request.url, 200, {}, _Empty())

    client.meta.events.register("before-send.s3.PutObject", intercept)
    client.put_object(Bucket=BUCKET, Key="notes/a.md", Body=b"hello")

    (request,) = sent
    assert request.url == f"https://storage.test/{BUCKET}/notes/a.md"
    assert [h for h in request.headers if "checksum" in h.lower()] == []


def test_the_client_disables_default_checksums(fs: Any) -> None:
    config = fs._s3.meta.config
    assert config.request_checksum_calculation == "when_required"
    assert config.response_checksum_validation == "when_required"


async def test_workspace_and_skills_land_on_different_prefixes(fs) -> None:
    await fs.awrite("report.md", "工作区")
    await fs.awrite(f"{_SKILL_DIR}/SKILL.md", "技能")

    assert await _keys_under(fs, "") == ["report.md"], "技能漏进了工作区列表"
    skill_key = f"test-user{_SKILL_DIR.removeprefix('/data')}/SKILL.md"
    assert fs.key_of(f"{_SKILL_DIR}/SKILL.md") == skill_key
    assert fs.key_of("report.md") == f"test-user/{fs.layout.workspace}/report.md"


async def test_deleting_the_workspace_leaves_skills_alone(fs) -> None:
    await fs.awrite("scratch.txt", "x")
    await fs.awrite(f"{_SKILL_DIR}/SKILL.md", "技能")

    await fs.adelete("", recursive=True)

    assert await _keys_under(fs, "") == []
    assert (await fs.asearch(f"{_SKILL_DIR}/")).keys == [f"{_SKILL_DIR}/SKILL.md"]


async def test_a_subagent_shares_the_parents_workspace_and_the_persons_skills(workspaces) -> None:
    parent_thread = f"test-parent-{uuid4()}"
    parent = workspaces(parent_thread)
    child = workspaces(f"test-child-{uuid4()}", workspace_dir=f"test/{parent_thread}")

    await parent.awrite("parent-note.md", "父写的")
    assert (await child.aread("parent-note.md")).file_data["content"] == "父写的"

    await child.awrite("child-note.md", "子写的")
    assert (await parent.aread("child-note.md")).file_data["content"] == "子写的"

    await parent.awrite(f"{_SKILL_DIR}/SKILL.md", "父改的技能")
    assert (await child.aread(f"{_SKILL_DIR}/SKILL.md")).file_data["content"] == "父改的技能"


async def test_common_prefixes_are_real_directories(fs) -> None:
    await fs.awrite("reports/q3.md", "a")
    await fs.awrite("reports/q4.md", "b")
    await fs.awrite("archive/old.md", "c")
    await fs.awrite("top.md", "d")

    result = await fs.asearch("")
    assert result.keys == ["top.md"], "深层文件被平铺进了当前层"
    assert sorted(result.common_prefixes) == ["archive/", "reports/"]

    nested = await fs.asearch("reports/")
    assert sorted(nested.keys) == ["reports/q3.md", "reports/q4.md"]


async def test_glob_reaches_across_directories(fs) -> None:
    await fs.awrite("a/b/c/deep.csv", "1")
    await fs.awrite("a/top.csv", "2")
    await fs.awrite("a/notes.md", "3")

    assert sorted((await fs.asearch("", pattern="**/*.csv")).keys) == [
        "a/b/c/deep.csv",
        "a/top.csv",
    ]


async def test_reading_pages_through_a_large_file(fs) -> None:
    await fs.awrite("big.txt", "\n".join(f"line{i}" for i in range(500)))

    page = await fs.aread("big.txt", offset=100, limit=5)
    assert page.file_data["content"].splitlines() == [f"line{i}" for i in range(100, 105)]
    assert page.next_offset == 105


async def test_non_ascii_survives_the_round_trip(fs) -> None:
    await fs.awrite("中文/笔记.md", "带 emoji 的正文 🚀\n第二行")
    assert (await fs.aread("中文/笔记.md")).file_data["content"] == "带 emoji 的正文 🚀\n第二行"
    assert await _keys_under(fs, "中文/") == ["中文/笔记.md"]


async def test_the_workspace_mount_point_is_not_a_subdirectory(fs) -> None:
    await fs.awrite(f"{fs.workdir}/absolute.md", "用绝对路径写的")

    assert "absolute.md" in (await fs.asearch("")).keys
    assert (await fs.aread("absolute.md")).file_data["content"] == "用绝对路径写的"
    assert (await fs.aread(f"{fs.workdir}/absolute.md")).file_data["content"] == "用绝对路径写的"
    key = f"test-user/{fs.layout.workspace}/absolute.md"
    assert fs.key_of(f"{fs.workdir}/absolute.md") == key


async def test_a_relative_workspace_directory_still_means_a_directory(fs) -> None:
    await fs.awrite("workspace/nested.md", "这是子目录")

    assert fs.key_of("workspace/nested.md") == (
        f"test-user/{fs.layout.workspace}/workspace/nested.md"
    )
    assert (await fs.asearch("")).common_prefixes == ["workspace/"]
    assert (await fs.aread("workspace/nested.md")).file_data["content"] == "这是子目录"


async def test_search_and_write_agree_on_the_mount_prefix(fs) -> None:
    await fs.awrite(f"{fs.workdir}/reports/q3.md", "季报")

    assert (await fs.asearch(f"{fs.workdir}/")).common_prefixes == ["reports/"]
    assert (await fs.asearch(f"{fs.workdir}/reports/")).keys == ["reports/q3.md"]
    assert (await fs.asearch("reports/")).keys == ["reports/q3.md"]


async def test_path_escape_is_rejected_before_it_reaches_the_key_namespace(fs) -> None:
    with pytest.raises(PathEscape):
        fs.key_of("../../../other-user/secrets.txt")
    assert "越出" in ((await fs.awrite("../../escaped.txt", "x")).error or "")
    assert await _keys_under(fs, "") == []
