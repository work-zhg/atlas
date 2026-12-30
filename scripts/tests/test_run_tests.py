from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import run_tests  # noqa: E402

ALWAYS = set(run_tests.READ_EVERYTHING)
AGENT = "agent-platform/services/agent"
MCP = "agent-platform/services/mcpgateway"


@pytest.fixture(scope="module")
def suite() -> run_tests.Suite:
    return run_tests.Suite()


@pytest.mark.parametrize(
    ("file", "runs"),
    [
        ("report/services/report/src/atlas_report/brand_new.py", {"report/services/report"}),
        ("report/services/report/tests/test_brand_new.py", {"report/services/report"}),
        ("report/services/report/README.md", set()),
        ("report/web/src/app/layout.tsx", set()),
        ("docs/guides/backend.md", set()),
        (
            f"{MCP}/tests/gateway_testkit.py",
            {
                MCP,
                AGENT,
                "monitoring/services/monitoring",
                "report/services/report",
                "teamflow/services/teamflow",
                "wiki/services/wiki",
            },
        ),
        ("deploy/local/config/accounts.yaml", {AGENT}),
        ("deploy/local/config/report.yaml", set()),
        (
            "infra-platform/libs/kube/src/atlas_kube/__init__.py",
            {
                "infra-platform/libs/kube",
                "infra-platform/accounts",
                AGENT,
                "dataplatform/services/dataplatform",
                "monitoring/services/monitoring",
            },
        ),
        ("agent-platform/pod/browserd/uv.lock", {"agent-platform/pod/browserd"}),
        (
            "infra-platform/libs/objectstore/src/atlas_objectstore/__init__.py",
            {
                "infra-platform/libs/objectstore",
                AGENT,
                "agent-platform/services/knowledge",
                "agent-platform/services/skill",
                "monitoring/services/monitoring",
                "report/services/report",
                "teamflow/services/teamflow",
                "usercenter/services/usercenter",
                "wiki/services/wiki",
                "wiki/skill",
            },
        ),
    ],
)
def test_a_change_runs_the_tests_that_use_it(
    suite: run_tests.Suite, file: str, runs: set[str]
) -> None:
    assert set(suite.affected([file])) == {f"{home}/tests" for home in runs} | ALWAYS


@pytest.mark.parametrize(
    "file",
    [
        "uv.lock",
        "pyproject.toml",
        "scripts/run_tests.py",
        ".github/workflows/ci.yml",
        "infra-platform/testing/mock_pg.py",
        "infra-platform/libs/servicekit/src/atlas_servicekit/errors.py",
        "infra-platform/libs/base/src/atlas_base/clock.py",
    ],
)
def test_what_every_test_uses_runs_everything(suite: run_tests.Suite, file: str) -> None:
    assert suite.affected([file]) == suite.directories


def test_what_is_registered_exists(suite: run_tests.Suite) -> None:
    assert {*run_tests.USES, *run_tests.READS, *ALWAYS} <= set(suite.directories)
    places = {place for found in suite.inputs.values() for place in found}
    assert [place for place in sorted(places) if not (ROOT / place).exists()] == []


def test_an_unknown_commit_runs_everything() -> None:
    assert run_tests.changed_since("") is None
    assert run_tests.changed_since("0" * 40) is None


def test_coverage_is_compared_only_where_every_test_ran(suite: run_tests.Suite) -> None:
    source = "message/services/message/src"
    chosen = suite.affected([f"{source}/atlas_message/settings.py"])
    measurable = suite.measurable(chosen)
    assert source in measurable
    assert "infra-platform/libs/redis/src" not in measurable
    assert suite.measurable(suite.directories) == suite.sources


def test_a_split_directory_keeps_every_file() -> None:
    directory = f"{AGENT}/tests"
    parts = run_tests.split(directory)
    files = [path for run in parts for path in run.paths]
    assert len(parts) > 1
    assert sorted(files) == sorted(
        str(p.relative_to(ROOT)) for p in (ROOT / directory).rglob("test_*.py")
    )


def test_reading_an_unregistered_file_is_reported(suite: run_tests.Suite) -> None:
    run = run_tests.Run("report/services/report/tests", (), "report")
    opened = {"docs/guides/backend.md", "report/testdata/expr-cases.json", "var/not-in-git"}
    result = run_tests.Result(run, True, "", frozenset(opened))
    assert run_tests.unregistered(suite, [result]) == [
        "report/services/report/tests 读了 docs/guides/backend.md"
    ]
