"""客户端每个请求现取口令：换口令不用重启。"""

from __future__ import annotations

from typing import Any

from atlas_objectstore import make_s3_client
from moto import mock_aws


def _signers(client: Any) -> list[str]:
    """记下每个请求是用哪个账号签的。"""
    seen: list[str] = []

    def note(request: Any, **_: Any) -> None:
        header = request.headers["Authorization"]
        header = header.decode() if isinstance(header, bytes) else header
        seen.append(header.split("Credential=")[1].split("/")[0])

    client.meta.events.register("before-send.s3", note)
    return seen


def test_every_request_uses_the_current_login() -> None:
    now = ("agent_a", "first-password")
    with mock_aws():
        client = make_s3_client(login=lambda: now, region="us-east-1")
        seen = _signers(client)
        client.create_bucket(Bucket="files")
        now = ("agent_b", "second-password")
        client.put_object(Bucket="files", Key="k", Body=b"x")
        assert client.get_object(Bucket="files", Key="k")["Body"].read() == b"x"
    assert seen == ["agent_a", "agent_b", "agent_b"]


def test_keeps_the_last_login_while_the_file_is_away() -> None:
    now: tuple[str, str] | None = ("agent_a", "first-password")
    with mock_aws():
        client = make_s3_client(login=lambda: now, region="us-east-1")
        seen = _signers(client)
        now = None
        client.list_buckets()
    assert seen == ["agent_a"]


def test_without_a_login_boto3_looks_in_its_usual_places(monkeypatch: Any) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "from-env")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    client = make_s3_client(login=lambda: None, region="us-east-1")
    seen = _signers(client)
    with mock_aws():
        client.list_buckets()
    assert len(seen) == 1
