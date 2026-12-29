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

POD = "charts/service/templates/_pod.tpl"
MIGRATE_LOGIN = "  - {name: migrate-login, mountPath: /etc/atlas-migrate, readOnly: true}\n"


@pytest.fixture
def deploy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "deploy"
    for part in ("charts", "services", "local/config", "local/params"):
        shutil.copytree(config_files.DEPLOY / part, root / part)
    monkeypatch.setattr(config_files, "DEPLOY", root)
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
        ("services/accounts.yaml", "atlas-db-skill-migrate, ", "", "atlas-db-skill-migrate"),
        (POD, "name: atlas-db-{{ $name }}\n", "name: atlas-db-kms\n", "没有从 atlas-db-report 挂"),
        (POD, MIGRATE_LOGIN, "", "atlas-agent-migrate"),
        ("local/config/report.yaml", "asyncpg://__HOST", "asyncpg://atlas:atlas@__HOST", "report"),
        ("local/config/kms.yaml", 'atlas_kms"', 'atlas_kmz"', "kms"),
        ("local/config/teamflow.yaml", "redis_url:", "#redis_url:", "teamflow"),
        ("services/skill.yaml", "storage: true\n", "", "没有从 atlas-oss-skill 挂"),
        ("services/accounts.yaml", ", atlas-oss-sandbox", "", "少了 atlas-oss-sandbox"),
        ("local/config/skill.yaml", '"atlas-dev"', '"atlas-prod"', "skill 用的桶"),
        (
            "local/config/accounts.yaml",
            ' "{uuid}/_knowledge/*", "{uuid}/_w',
            ' "{uuid}/_w',
            "agent 能写 knowledge 的",
        ),
        ("local/config/accounts.yaml", ' deny: ["{uuid}/_*"],', "", "sandbox 能写 skill 的"),
        ("local/config/report.yaml", "database_url:", "databse_url:", "是不是 database_url"),
        ("local/params/logquery.json", '": ', 'x": ', "这个系统参数"),
        ("local/params/agent.json", '_running_runs": 20', '_running_runs": "多"', "running_runs"),
        ("services/report.yaml", "  provider_keys:", "  provider_keyz:", "不对应任何设置"),
        ("services/report.yaml", "service: report", "service: report\nservice: report", "重复的键"),
        (POD, "runAsNonRoot: true, ", "", "普通用户"),
        (POD, "readOnlyRootFilesystem: true, ", "", "根目录只读"),
        (POD, "- name: POD_IP", "- name: UC_BASE_URL", "用了环境变量 UC_BASE_URL"),
        ("services/report.yaml", "    replicas: 2", "    replica: 2", "replica"),
        ("services/report.yaml", "    port: 8080", "    port: 8130", "8080"),
        ("local/config/report.yaml", "http_port: 8080\n", "", "配置里的 http_port 是 8130"),
        ("local/config/modelgateway.yaml", "gateway_port: 8080\n", "", "gateway_port 是 8091"),
    ],
)
def test_a_mistake_is_reported(deploy: Path, file: str, old: str, new: str, says: str) -> None:
    path = deploy / file
    text = path.read_text(encoding="utf-8")
    assert old in text, "文件改了写法，这条测试也要跟着改"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    problems = config_files.check_deployment()
    assert problems and says in "\n".join(problems)


def test_a_service_missing_from_the_account_list_is_reported(deploy: Path) -> None:
    path = deploy / "local/config/accounts.yaml"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    kept = [line for line in lines if not line.startswith("  coderepo:")]
    assert len(kept) == len(lines) - 1
    path.write_text("".join(kept), encoding="utf-8")
    assert any("coderepo" in p for p in config_files.check_deployment())
