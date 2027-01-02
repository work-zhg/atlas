from __future__ import annotations

from uuid import uuid4

import boto3
import pytest
from atlas_agent.providers.filesystem import PathEscape, Workspace, WorkspaceListing
from moto import mock_aws

BUCKET = "ws-files"
USER = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def s3():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


def test_lists_files_written_outside_the_platform(s3) -> None:  # type: ignore[no-untyped-def]
    parent = uuid4()
    fs = Workspace(s3, bucket=BUCKET, user_id=USER, thread_id=parent, workspace_dir="Q3 分析")
    ws = f"{USER}/files/Q3 分析"
    s3.put_object(Bucket=BUCKET, Key=f"{ws}/index.html", Body=b"<html>")
    s3.put_object(Bucket=BUCKET, Key=f"{ws}/assets/app.js", Body=b"x" * 10)
    s3.put_object(Bucket=BUCKET, Key=f"{ws}/.cache/tmp", Body=b"hidden")
    s3.put_object(Bucket=BUCKET, Key=f"{USER}/skills/a/1/SKILL.md", Body=b"skill")
    s3.put_object(Bucket=BUCKET, Key=f"{ws}/.atlas/{parent}/large_tool_results/x", Body=b"sys")

    files, truncated = WorkspaceListing(fs).list()
    assert [(f["path"], f["size"]) for f in files] == [("assets/app.js", 10), ("index.html", 6)]
    assert truncated is False
    assert all(f["modified_at"] for f in files)

    child = Workspace(s3, bucket=BUCKET, user_id=USER, thread_id=uuid4(), workspace_dir="Q3 分析")
    assert [f["path"] for f in WorkspaceListing(child).list()[0]] == ["assets/app.js", "index.html"]


async def test_truncates_long_listings(s3) -> None:  # type: ignore[no-untyped-def]
    fs = Workspace(s3, bucket=BUCKET, user_id=USER, thread_id=uuid4(), workspace_dir="w")
    for i in range(5):
        await fs.awrite(f"f{i}.txt", "x")
    files, truncated = WorkspaceListing(fs).list(max_keys=3)
    assert len(files) == 3 and truncated is True


async def test_download_is_confined_to_the_workspace(s3) -> None:  # type: ignore[no-untyped-def]
    fs = Workspace(s3, bucket=BUCKET, user_id=USER, thread_id=uuid4(), workspace_dir="w")
    await fs.awrite("report.md", "# 报告")
    body, size = WorkspaceListing(fs).open("report.md")
    assert body.read().decode() == "# 报告" and size == len("# 报告".encode())
    assert WorkspaceListing(fs).open(f"{fs.workdir}/report.md")[1] == size
    bound = Workspace(
        s3, bucket=BUCKET, user_id=USER, thread_id=uuid4(), workspace_dir="w", skills=[("a", 1)]
    )
    with pytest.raises(PathEscape):
        WorkspaceListing(bound).open("/data/skills/a/1/SKILL.md")
    with pytest.raises(PathEscape):
        WorkspaceListing(fs).open("/data/files/other/report.md")
