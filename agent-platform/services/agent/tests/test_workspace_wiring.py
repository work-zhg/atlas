from __future__ import annotations

from uuid import uuid4

import boto3
import pytest
from atlas_agent.providers.filesystem import Workspace, make_workspace
from atlas_agent.settings import Settings
from moto import mock_aws


def test_no_bucket_means_no_filesystem() -> None:
    settings = Settings()
    assert settings.workspace_configured is False
    assert make_workspace(settings, uuid4(), uuid4(), "w") is None


def test_bucket_yields_oss_filesystem() -> None:
    with mock_aws():
        settings = Settings(oss_bucket="atlas-test", oss_endpoint="http://x")
        fs = make_workspace(settings, uuid4(), uuid4(), "w")
        assert isinstance(fs, Workspace)


def test_each_session_gets_its_own_prefix() -> None:
    with mock_aws():
        settings = Settings(oss_bucket="atlas-test", oss_endpoint="http://x")
        a = make_workspace(settings, "u1", "t-a", "2026-11-12/t-a")
        b = make_workspace(settings, "u1", "t-b", "Q3 分析")
        assert a.key_of("x.md") != b.key_of("x.md")
        assert a.key_of("x.md") == "u1/files/2026-11-12/t-a/x.md"
        assert a.workdir == "/data/files/2026-11-12/t-a"
        assert b.key_of("x.md") == "u1/files/Q3 分析/x.md"


@pytest.mark.parametrize("tools", [("filesystem",), ("filesystem", "bash")])
def test_filesystem_tools_absent_without_workspace(tools: tuple[str, ...]) -> None:
    from atlas_engine.kernel.middleware.filesystem import FilesystemMiddleware

    middleware = FilesystemMiddleware(filesystem=None)
    assert middleware.tools == []


def test_end_to_end_roundtrip_through_wiring() -> None:
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="atlas-test")
        settings = Settings(oss_bucket="atlas-test")
        fs = make_workspace(settings, uuid4(), uuid4(), "w")
        assert fs is not None
        fs.write("notes/a.md", "hello")
        assert fs.read("notes/a.md").file_data["content"] == "hello"
        assert fs.search("notes/").keys == ["notes/a.md"]
