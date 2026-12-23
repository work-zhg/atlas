"""配置检查脚本自己的测试：现在的清单是对的；故意改错一处，要能报出来。"""

from __future__ import annotations

import importlib.util
import shutil
import socket
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "config_files.py"
_spec = importlib.util.spec_from_file_location("config_files", SCRIPT)
assert _spec is not None and _spec.loader is not None
config_files = importlib.util.module_from_spec(_spec)
sys.modules["config_files"] = config_files
_spec.loader.exec_module(config_files)

_REPORT_PORTS = (
    "ports: [{containerPort: 8130, name: http}, {containerPort: 9464, name: metrics}]\n"
    "          volumeMounts: ["
)
_MIGRATE_LOGIN = "{name: migrate-login, mountPath: /etc/atlas-migrate, readOnly: true}, "


@pytest.fixture
def manifests(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "local"
    shutil.copytree(config_files.MANIFESTS, root)
    monkeypatch.setattr(config_files, "MANIFESTS", root)
    return root


@pytest.mark.parametrize("service", sorted(config_files.SERVICES))
def test_a_template_reads_the_same_on_every_machine(service: str) -> None:
    text = config_files.template(service)
    assert socket.gethostname() not in text, "默认值里有本机的名字：换台机器生成的模板就不一样"
    assert f'"{Path.home()}/' not in text, "默认值里有本机的目录：换台机器生成的模板就不一样"


def test_what_we_deploy_is_right() -> None:
    assert config_files.check_deployment() == []


@pytest.mark.parametrize(
    ("file", "old", "new", "says"),
    [
        # 账号
        ("14-accounts.yaml", "atlas-db-skill-migrate, ", "", "atlas-db-skill-migrate"),
        ("54-report.yaml", "name: atlas-db-report\n", "name: atlas-db-kms\n", "atlas-report"),
        ("54-report.yaml", _REPORT_PORTS, _REPORT_PORTS + _MIGRATE_LOGIN, "atlas-report"),
        ("29-server-migrate.yaml", _MIGRATE_LOGIN, "", "atlas-server-migrate"),
        ("config/report.yaml", "asyncpg://__HOST", "asyncpg://atlas:atlas@__HOST", "report"),
        ("config/kms.yaml", 'atlas_kms"', 'atlas_kmz"', "kms"),
        ("config/teamflow.yaml", "redis_url:", "#redis_url:", "teamflow"),
        # 配置文件
        ("config/report.yaml", "database_url:", "databse_url:", "是不是 database_url"),
        # 容器
        ("14-accounts.yaml", "runAsNonRoot: true, ", "", "普通用户"),
        (
            "54-report.yaml",
            _REPORT_PORTS,
            "env: [{name: UC_BASE_URL, value: x}]\n          " + _REPORT_PORTS,
            "用了环境变量 UC_BASE_URL",
        ),
    ],
)
def test_a_mistake_is_reported(manifests: Path, file: str, old: str, new: str, says: str) -> None:
    path = manifests / file
    text = path.read_text(encoding="utf-8")
    assert old in text, "清单改了写法，这条测试也要跟着改"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    problems = config_files.check_deployment()
    assert problems and says in "\n".join(problems)


def test_a_service_missing_from_the_account_list_is_reported(manifests: Path) -> None:
    path = manifests / "config/accounts.yaml"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    kept = [line for line in lines if not line.startswith("  coderepo:")]
    assert len(kept) == len(lines) - 1
    path.write_text("".join(kept), encoding="utf-8")
    assert any("coderepo" in p for p in config_files.check_deployment())
