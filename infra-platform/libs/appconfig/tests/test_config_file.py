"""部署配置从文件读：先后、写错报错、集群里漏配报错。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from atlas_appconfig import AppSettings, ConfigFileError, config_file, param
from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import SettingsConfigDict


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """当成集群里的 /etc/atlas-config。"""
    monkeypatch.setattr(config_file, "DEPLOYED_DIR", tmp_path)
    (tmp_path / "demo.yaml").write_text("database_url: postgres://db\n")
    return tmp_path


def _load(**kw: Any) -> Any:
    class Demo(AppSettings):
        config_name = "demo"
        model_config = SettingsConfigDict(
            env_prefix="DEMO_", extra="ignore", populate_by_name=True, env_file=kw.pop("env", None)
        )

        database_url: str = "postgres://localhost/demo"
        otel_endpoint: str = "http://127.0.0.1:4318"
        bucket: str | None = Field(
            None, validation_alias=AliasChoices("DEMO_OSS_BUCKET", "OSS_BUCKET")
        )
        origins: list[str] = Field(default_factory=list)
        threads: int = 4
        token: SecretStr = SecretStr("")
        keys: dict[str, str] = Field(default_factory=dict)
        limit: int = param(32, name="run.limit", description="上限")

    return Demo(**kw)


def test_reads_yaml_overlay_and_secret_files(config: Path) -> None:
    (config / "demo.yaml").write_text(
        "database_url: postgres://db\nbucket: b1\norigins: [https://a]\nthreads: 2\ntoken:\n"
    )
    (config / "demo-worker.yaml").write_text("threads: 1\n")
    secrets = config / "demo.secrets"
    secrets.mkdir()
    (secrets / "token").write_text("s3cret\n")
    (secrets / "keys").write_text('{"1": "k"}')
    got = _load()
    assert (got.database_url, got.bucket, got.origins) == ("postgres://db", "b1", ["https://a"])
    assert (got.threads, got.token.get_secret_value(), got.keys) == (1, "s3cret", {"1": "k"})


def test_precedence_is_env_then_file_then_dotenv(
    config: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (config / "demo.yaml").write_text("database_url: postgres://db\nbucket: file\nthreads: 2\n")
    dotenv = tmp_path / ".env"
    dotenv.write_text("DEMO_THREADS=9\nOSS_BUCKET=dotenv\n")
    got = _load(env=dotenv)
    assert (got.threads, got.bucket) == (2, "file")
    # 环境变量用哪个别名写都盖得过文件
    monkeypatch.setenv("DEMO_THREADS", "7")
    monkeypatch.setenv("OSS_BUCKET", "env")
    got = _load(env=dotenv)
    assert (got.threads, got.bucket) == (7, "env")
    assert _load(threads=5).threads == 5


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("databse_url: x", "没有 databse_url 这一项"),
        ("limit: 3", "limit 是系统参数（run.limit）"),
        ("- a", "字段名: 值"),
        ("a: [", "不是合法的 YAML"),
    ],
)
def test_mistakes_stop_the_service(config: Path, text: str, message: str) -> None:
    (config / "demo.yaml").write_text(text)
    with pytest.raises(ConfigFileError, match=re.escape(message)):
        _load()


def test_missing_address_is_not_silently_localhost(
    config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (config / "demo.yaml").unlink()
    with pytest.raises(ConfigFileError, match=r"缺这些必填项：database_url$"):
        _load()
    monkeypatch.setenv("DEMO_DATABASE_URL", "postgres://env")
    assert _load().database_url == "postgres://env"


def test_bad_secret_does_not_leak_its_value(config: Path) -> None:
    (config / "demo.secrets").mkdir()
    (config / "demo.secrets/keys").write_text("p4ss-not-json")
    with pytest.raises(ConfigFileError) as exc:
        _load()
    assert "p4ss" not in str(exc.value) and exc.value.__cause__ is None


def test_without_config_files_local_development_still_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_file, "config_dir", lambda: tmp_path / "none")
    assert _load().database_url == "postgres://localhost/demo"
