from __future__ import annotations

from uuid import uuid4

import boto3
import pytest
from atlas_agent.providers.filesystem import PathEscape, Workspace
from atlas_agent.providers.filesystem.workspace import READ_MAX_BYTES
from atlas_engine.contracts import NO_FILE, FilesystemProtocol, version_of
from botocore.exceptions import ClientError
from moto import mock_aws

BUCKET = "atlas-test"
USER = "u-test"


@pytest.fixture
def s3():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


@pytest.fixture
def fs(s3):
    return Workspace(
        s3, bucket=BUCKET, user_id=USER, thread_id=uuid4(), workspace_dir="2026-11-12/t"
    )


@pytest.fixture
def two_sessions():
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket=BUCKET)
        a = Workspace(s3, bucket=BUCKET, user_id=USER, thread_id="t-a", workspace_dir="t-a")
        b = Workspace(s3, bucket=BUCKET, user_id=USER, thread_id="t-b", workspace_dir="t-b")
        yield a, b


def test_satisfies_filesystem_protocol(fs) -> None:
    assert isinstance(fs, FilesystemProtocol)


@pytest.mark.parametrize(
    "escape",
    [
        "../../other/x",
        "../../../etc/passwd",
        "a/../../../../x",
        "./../../x",
        "/../../x",
    ],
)
async def test_path_escapes_are_rejected(fs, escape: str) -> None:
    with pytest.raises(PathEscape, match="越出"):
        fs.key_of(escape)
    assert "越出" in ((await fs.awrite(escape, "x")).error or "")
    assert "越出" in ((await fs.aread(escape)).error or "")


def test_dot_dot_inside_the_workspace_is_fine(fs) -> None:
    assert fs.key_of("a/b/../c.md") == fs.key_of("a/c.md")
    assert fs.key_of(f"{fs.workdir}/a/../c.md") == fs.key_of("c.md")


async def test_escaping_into_another_session_is_rejected(two_sessions) -> None:
    a, b = two_sessions
    await b.awrite("secret.md", "b 的秘密")
    other = "../../t-b/workspace/secret.md"
    assert (await a.aread(other)).error and "越出" in (await a.aread(other)).error
    assert "越出" in ((await a.awrite(other, "覆盖")).error or "")
    assert (await b.aread("secret.md")).file_data["content"] == "b 的秘密"


@pytest.mark.parametrize("bad", ["", "/", ".", "./", "/.."])
def test_root_itself_is_not_a_file(fs, bad: str) -> None:
    with pytest.raises(PathEscape):
        fs.key_of(bad)


@pytest.mark.parametrize("workdir", [True, False])
async def test_root_operations_return_errors_not_raise(fs, workdir: bool) -> None:
    bad = fs.workdir if workdir else "/"
    assert "目录本身" in ((await fs.aread(bad)).error or "")
    assert "目录本身" in ((await fs.awrite(bad, "x")).error or "")
    assert "目录本身" in ((await fs.aload(bad)).error or "")
    assert "目录本身" in ((await fs.adelete(bad)).error or "")


@pytest.mark.parametrize("legacy", ["/workspace/a.md", "/skills/x/SKILL.md"])
async def test_legacy_mount_paths_are_rejected_with_the_new_one(fs, legacy: str) -> None:
    error = (await fs.awrite(legacy, "x")).error or ""
    assert "旧的路径" in error and fs.workdir in error


async def test_real_paths_and_relative_paths_are_the_same_file(fs) -> None:
    await fs.awrite(f"{fs.workdir}/reports/q3.md", "三季度")
    assert (await fs.aread("reports/q3.md")).file_data["content"] == "三季度"
    assert fs.key_of("reports/q3.md") == f"{USER}/{fs.layout.workspace}/reports/q3.md"


async def test_a_relative_data_directory_is_a_workspace_subdirectory(fs) -> None:
    await fs.awrite("/data/raw.csv", "a,b")
    assert fs.key_of("/data/raw.csv") == f"{USER}/{fs.layout.workspace}/data/raw.csv"
    assert (await fs.aread(f"{fs.workdir}/data/raw.csv")).file_data["content"] == "a,b"
    assert (await fs.asearch("data/")).keys == ["data/raw.csv"]
    with pytest.raises(PathEscape, match="越出"):
        fs.key_of("/data/../etc/passwd")


async def test_other_roots_under_data_are_not_reachable(fs) -> None:
    others = (
        "/data/files/other/a.md",
        "/data/files/a.md",
        "/data/skills/x/1/SKILL.md",
        "/data/home/.claude/x",
    )
    for path in others:
        assert "不在本会话能用的目录里" in ((await fs.aread(path)).error or "")


def test_null_byte_is_rejected(fs) -> None:
    with pytest.raises(PathEscape):
        fs.key_of("a\x00b")


async def test_sessions_cannot_reach_each_other(two_sessions) -> None:
    a, b = two_sessions
    await a.awrite("secret.txt", "A 的内容")

    assert (await b.aread("secret.txt")).error is not None
    assert (await b.aread("../t-a/workspace/secret.txt")).error is not None
    assert (await b.asearch("")).keys == []


async def test_write_then_read_roundtrip(fs) -> None:
    await fs.awrite("reports/q3.md", "line1\nline2\nline3\n")
    result = await fs.aread("reports/q3.md")
    assert result.error is None
    assert "line2" in result.file_data["content"]


async def test_read_missing_file_reports_error(fs) -> None:
    result = await fs.aread("nope.txt")
    assert result.error is not None and "not found" in result.error


async def test_storage_trouble_is_reported_as_such_not_as_missing(fs) -> None:
    await fs.awrite("notes.md", "原来的内容")
    real = fs.objects._s3

    class Down:
        def __getattr__(self, name: str):
            def fail(**_):
                raise ClientError({"Error": {"Code": "503"}}, name)

            return fail

    fs.objects._s3 = Down()
    results = [
        await fs.aread("notes.md"),
        await fs.asearch(""),
        await fs.aload("notes.md"),
        await fs.awrite("notes.md", "新的"),
        await fs.adelete("notes.md"),
    ]
    for result in results:
        assert "稍后重试" in (result.error or "") and "not found" not in (result.error or "")
    with pytest.raises(ClientError):
        await fs.aread_bytes("notes.md", max_bytes=100)

    fs.objects._s3 = real
    assert (await fs.aread("notes.md")).file_data["content"] == "原来的内容"


async def test_read_paginates_by_line(fs) -> None:
    await fs.awrite("big.txt", "\n".join(f"line{i}" for i in range(100)))
    page = await fs.aread("big.txt", offset=10, limit=5)
    assert page.error is None
    lines = page.file_data["content"].splitlines()
    assert lines == ["line10", "line11", "line12", "line13", "line14"]
    assert page.next_offset == 15


async def test_oversized_read_points_at_execute(fs) -> None:
    await fs.awrite("huge.log", "x" * (READ_MAX_BYTES + 1))
    result = await fs.aread("huge.log")
    assert result.error is not None
    assert "execute" in result.error and "sed" in result.error


async def test_write_overwrites(fs) -> None:
    await fs.awrite("a.txt", "第一版")
    await fs.awrite("a.txt", "第二版")
    assert (await fs.aread("a.txt")).file_data["content"] == "第二版"


async def test_loading_gives_the_whole_text_and_its_version(fs) -> None:
    written = await fs.awrite("cfg.yaml", "mode: draft\n")
    found = await fs.aload("cfg.yaml")
    assert found.content == "mode: draft\n" and found.error is None
    assert found.version == written.version == version_of("mode: draft\n")
    assert (await fs.aread("cfg.yaml", offset=0, limit=1)).version == found.version


async def test_a_file_that_is_not_there_has_no_version(fs) -> None:
    missing = await fs.aload("nope.txt")
    assert (missing.content, missing.version, missing.error) == (None, NO_FILE, None)


async def test_a_binary_file_has_a_version_but_no_text(fs) -> None:
    await fs.aput("logo.png", b"\x89PNG\xff\xfe")
    found = await fs.aload("logo.png")
    assert found.content is None and found.version == version_of(b"\x89PNG\xff\xfe")


async def test_oversized_load_points_at_execute(fs) -> None:
    await fs.awrite("huge.txt", "y" * (READ_MAX_BYTES + 1))
    found = await fs.aload("huge.txt")
    assert found.content is None and "execute" in (found.error or "")


async def test_writing_over_a_version_someone_changed_is_a_conflict(fs) -> None:
    seen = await fs.awrite("a.txt", "第一版")
    await fs.awrite("a.txt", "别人改的")
    result = await fs.awrite("a.txt", "我的", expect=seen.version)
    assert result.conflict and result.error is None
    assert (await fs.aload("a.txt")).content == "别人改的"
    again = await fs.awrite("a.txt", "我的", expect=(await fs.aload("a.txt")).version)
    assert not again.conflict and (await fs.aload("a.txt")).content == "我的"


async def test_a_new_file_must_not_exist_yet(fs) -> None:
    assert not (await fs.awrite("new.md", "x", expect=NO_FILE)).conflict
    assert (await fs.awrite("new.md", "y", expect=NO_FILE)).conflict
    assert (await fs.aload("new.md")).content == "x"


async def test_deleting_checks_the_version_too(fs) -> None:
    seen = await fs.awrite("a.txt", "第一版")
    await fs.awrite("a.txt", "别人改的")
    assert (await fs.adelete("a.txt", expect=seen.version)).conflict
    now = (await fs.aload("a.txt")).version
    result = await fs.adelete("a.txt", expect=now)
    assert result.error is None and not result.conflict
    assert (await fs.aload("a.txt")).version == NO_FILE


async def test_search_lists_one_level_with_common_prefixes(fs) -> None:
    await fs.awrite("a.txt", "1")
    await fs.awrite("reports/q3.md", "2")
    await fs.awrite("reports/q4.md", "3")

    result = await fs.asearch("")
    assert result.keys == ["a.txt"]
    assert result.common_prefixes == ["reports/"]


async def test_search_with_prefix(fs) -> None:
    await fs.awrite("reports/q3.md", "1")
    await fs.awrite("reports/q4.md", "2")
    await fs.awrite("other/x.md", "3")

    result = await fs.asearch("reports/")
    assert sorted(result.keys) == ["reports/q3.md", "reports/q4.md"]


async def test_search_pattern_filters_by_name(fs) -> None:
    await fs.awrite("reports/q3.md", "1")
    await fs.awrite("reports/data.csv", "2")

    result = await fs.asearch("reports/", pattern="*.md")
    assert result.keys == ["reports/q3.md"]


async def test_search_double_star_recurses(fs) -> None:
    await fs.awrite("a/b/c/deep.csv", "1")
    await fs.awrite("a/top.csv", "2")
    await fs.awrite("a/b/skip.md", "3")

    result = await fs.asearch("", pattern="**/*.csv")
    assert sorted(result.keys) == ["a/b/c/deep.csv", "a/top.csv"]


async def test_search_truncates_and_says_so(fs) -> None:
    for i in range(20):
        await fs.awrite(f"bulk/f{i:02d}.txt", "x")

    result = await fs.asearch("bulk/", max_keys=5)
    assert len(result.keys) == 5
    assert result.truncated is True


async def test_search_empty_workspace_is_not_an_error(fs) -> None:
    result = await fs.asearch("")
    assert result.error is None and result.keys == [] and result.truncated is False


async def test_delete_single_object(fs) -> None:
    await fs.awrite("a.txt", "1")
    assert (await fs.adelete("a.txt")).error is None
    assert (await fs.aread("a.txt")).error is not None


async def test_delete_missing_reports_error(fs) -> None:
    assert (await fs.adelete("nope.txt")).error is not None


async def test_delete_recursive_removes_whole_prefix(fs) -> None:
    await fs.awrite("junk/a.txt", "1")
    await fs.awrite("junk/nested/b.txt", "2")
    await fs.awrite("keep.txt", "3")

    assert (await fs.adelete("junk", recursive=True)).error is None
    assert (await fs.asearch("", pattern="**/*")).keys == ["keep.txt"]


async def test_delete_recursive_on_empty_prefix_reports_error(fs) -> None:
    assert (await fs.adelete("nothing-here", recursive=True)).error is not None


async def test_search_skips_dot_prefixes_by_default(fs) -> None:
    await fs.awrite("report.md", "我的产物")
    await fs.awrite(".cache/build/a.o", "缓存")
    await fs.awrite(".cache/build/b.o", "缓存")

    result = await fs.asearch("")
    assert result.keys == ["report.md"]
    assert ".cache/" not in result.common_prefixes


async def test_search_shows_hidden_when_prefix_is_explicit(fs) -> None:
    await fs.awrite(".cache/build/a.o", "缓存")
    assert (await fs.asearch(".cache/")).common_prefixes == [".cache/build/"]
    assert (await fs.asearch(".cache/build/")).keys == [".cache/build/a.o"]


async def test_skills_are_not_in_the_workspace_at_all(s3) -> None:
    fs = Workspace(
        s3,
        bucket=BUCKET,
        user_id=USER,
        thread_id=uuid4(),
        workspace_dir="w",
        skills=[("dataviz", 1)],
    )
    await fs.awrite("report.md", "我的产物")
    await fs.awrite("/data/skills/dataviz/1/SKILL.md", "技能")

    assert fs.key_of("/data/skills/dataviz/1/SKILL.md") == f"{USER}/skills/dataviz/1/SKILL.md"

    assert (await fs.asearch("")).keys == ["report.md"]
    assert (await fs.asearch("")).common_prefixes == []

    assert (await fs.asearch("/data/skills/dataviz/1/")).keys == ["/data/skills/dataviz/1/SKILL.md"]
    assert (await fs.aread("/data/skills/dataviz/1/SKILL.md")).file_data[
        "content"
    ].strip() == "技能"


async def test_subagent_shares_parent_workspace(s3) -> None:
    parent = Workspace(
        s3, bucket=BUCKET, user_id=USER, thread_id="t-parent", workspace_dir="Q3 分析"
    )
    child = Workspace(s3, bucket=BUCKET, user_id=USER, thread_id="t-child", workspace_dir="Q3 分析")

    assert child.workdir == parent.workdir == "/data/files/Q3 分析"
    assert child.layout.atlas_dir != parent.layout.atlas_dir

    await parent.awrite("shared.md", "父写的")
    assert (await child.aread("shared.md")).file_data["content"].strip() == "父写的"

    await child.awrite("child.md", "子写的")
    assert (await parent.aread("child.md")).file_data["content"].strip() == "子写的"


async def test_hidden_is_judged_per_segment(fs) -> None:
    await fs.awrite("reports/.draft.md", "草稿")
    await fs.awrite("reports/final.md", "定稿")
    assert (await fs.asearch("reports/")).keys == ["reports/final.md"]


async def test_offloads_land_in_the_sessions_hidden_dir(fs) -> None:
    from atlas_agent.providers.filesystem import WorkspaceListing

    atlas = fs.layout.real(fs.layout.atlas_dir)
    await fs.awrite("report.md", "我的产物")
    await fs.awrite(f"{atlas}/large_tool_results/call-1", "很长的结果")

    assert fs.key_of(f"{atlas}/large_tool_results/call-1") == (
        f"{USER}/{fs.layout.workspace}/.atlas/{fs.layout.thread_id}/large_tool_results/call-1"
    )
    assert (await fs.aread(f"{atlas}/large_tool_results/call-1")).file_data[
        "content"
    ] == "很长的结果"
    assert (await fs.asearch("")).keys == ["report.md"]
    assert (await fs.asearch("")).common_prefixes == []
    assert [f["path"] for f in WorkspaceListing(fs).list()[0]] == ["report.md"]


async def test_subagent_and_parent_share_one_skill_copy(s3) -> None:
    from atlas_agent.providers.filesystem.skill_copy import SkillMeta, seed_session_skills

    s3.put_object(Bucket=BUCKET, Key="_skills/dataviz/1/SKILL.md", Body=b"v1")

    parent = Workspace(
        s3,
        bucket=BUCKET,
        user_id=USER,
        thread_id="t-parent",
        workspace_dir="d",
        skills=[("dataviz", 1)],
    )
    child = Workspace(
        s3,
        bucket=BUCKET,
        user_id=USER,
        thread_id="t-child",
        workspace_dir="d",
        skills=[("dataviz", 1)],
    )
    metas = [SkillMeta("dataviz", 1, "画图")]
    await seed_session_skills(parent, metas)
    await seed_session_skills(child, metas)

    keys = {o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET, Prefix=USER)["Contents"]}
    assert f"{USER}/skills/dataviz/1/SKILL.md" in keys
    assert not any("/t-parent/" in k or "/t-child/" in k for k in keys)

    await child.awrite("/data/skills/dataviz/1/SKILL.md", "子智能体改过的")
    assert (await parent.aread("/data/skills/dataviz/1/SKILL.md")).file_data[
        "content"
    ] == "子智能体改过的"
