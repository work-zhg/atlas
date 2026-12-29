from __future__ import annotations

import io
import json
import logging
import shutil
import socket
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from atlas_appconfig import config_file, param_keys
from atlas_base import RequestContext, background, entering, localize, localize_all
from atlas_servicekit import (
    Service,
    ServiceIdentity,
    ServiceSettings,
    UTCDateTime,
    make_engine,
    make_sessions,
    serve_metrics,
    setup_logging,
    transaction,
    watch_jobs,
)
from atlas_servicekit.db import SpokenJSON, SpokenText
from atlas_servicekit.i18n import t
from atlas_servicekit.logs import apply_levels
from prometheus_client import REGISTRY
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict
from sqlalchemy import Column, Integer, MetaData, Table, event, insert, select
from sqlalchemy.dialects import mysql, postgresql

RID = "0123456789abcdef0123456789abcdef"
WHO = ServiceIdentity("demo", "serve", "20261223-abc", "demo-1")


class DemoSettings(ServiceSettings):
    config_name = "demo"
    model_config = SettingsConfigDict(env_prefix="ATLAS_DEMO_", env_file=None)

    http_port: int = 8999
    database_url: str = "postgresql+asyncpg://atlas:atlas@db:5432/demo"
    api_key: SecretStr | None = None


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    saved, level = list(root.handlers), root.level
    yield
    root.handlers[:] = saved
    root.setLevel(level)
    apply_levels(DemoSettings(log_level="WARNING"))
    root.setLevel(level)


@pytest.fixture
def mounted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(config_file, "DEPLOYED_DIR", tmp_path)
    (tmp_path / "demo.yaml").write_text("database_url: postgresql+asyncpg://db:5432/demo\n")
    (tmp_path / "demo.secrets").mkdir()
    (tmp_path / "demo.secrets/database_user").write_text("demo_a\n")
    (tmp_path / "demo.secrets/database_password").write_text("p@ss/1\n")
    return tmp_path


def _logged(settings: ServiceSettings, **options: Any) -> io.StringIO:
    out = io.StringIO()
    setup_logging(WHO, settings, stream=out, **options)
    return out


def test_one_json_line_with_where_it_came_from() -> None:
    out = _logged(DemoSettings(), fields=lambda: {"tenant": "t1"})
    with entering(RequestContext(RID)):
        logging.getLogger("atlas_demo").info("取了 %d 行", 3, extra={"rows": 3})
        with background("job:sync"):
            logging.getLogger("atlas_demo").warning("重试")
    first, second = (json.loads(line) for line in out.getvalue().splitlines())
    assert first["msg"] == "取了 3 行" and first["rows"] == 3 and first["tenant"] == "t1"
    assert (first["service"], first["version"], first["instance"]) == (
        "demo",
        "20261223-abc",
        "demo-1",
    )
    assert first["request_id"] == RID and "task" not in first
    assert second["task"] == "job:sync" and second["caused_by"] == RID
    assert second["request_id"] != RID and second["level"] == "WARNING"


def test_a_failure_is_one_line_and_never_huge() -> None:
    out = _logged(DemoSettings())
    try:
        raise RuntimeError("开头" + "x" * 50_000 + "结尾")
    except RuntimeError:
        logging.getLogger("atlas_demo").exception("失败")
    [line] = out.getvalue().splitlines()
    exc = json.loads(line)["exc"]
    assert len(exc) < 20_000 and "Traceback" in exc and exc.rstrip().endswith("结尾")


def test_people_get_text() -> None:
    out = _logged(DemoSettings(log_format="text"))
    with entering(RequestContext(RID)):
        logging.getLogger("atlas_demo").info("好了")
    assert "INFO    atlas_demo: 好了  [request_id=01234567…]" in out.getvalue()


def test_levels_can_be_changed_and_put_back() -> None:
    settings = DemoSettings()
    out = _logged(settings)
    noisy = logging.getLogger("atlas_demo.query")
    noisy.debug("看不到")
    settings.log_modules = {"atlas_demo.query": "debug"}
    apply_levels(settings)
    noisy.debug("看得到")
    logging.getLogger("atlas_demo.other").debug("看不到")
    settings.log_modules = {}
    apply_levels(settings)
    noisy.debug("看不到")
    assert [json.loads(x)["msg"] for x in out.getvalue().splitlines()] == ["看得到"]


def test_http_client_logs_are_quiet_by_default() -> None:
    _logged(DemoSettings())
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING


def test_log_parameters_belong_to_every_service() -> None:
    assert {"log.level", "log.modules"} <= {k.name for k in param_keys(DemoSettings)}


def test_the_login_is_read_from_the_mounted_files_every_time(mounted: Path) -> None:
    settings = DemoSettings()
    assert settings.database_dsn() == "postgresql+asyncpg://demo_a:p%40ss%2F1@db:5432/demo"
    (mounted / "demo.secrets/database_user").write_text("demo_b")
    login = settings.database_login()
    assert login is not None and login.user == "demo_b"
    assert "p@ss" not in repr(login)


def test_user_and_password_always_come_from_the_same_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_file, "DEPLOYED_DIR", tmp_path)

    def publish(version: str) -> None:
        folder = tmp_path / f"..{version}" / "demo.secrets"
        folder.mkdir(parents=True)
        (folder / "database_user").write_text(f"user-{version}")
        (folder / "database_password").write_text(f"password-{version}")
        (tmp_path / "..next").symlink_to(f"..{version}")
        (tmp_path / "..next").rename(tmp_path / "..data")

    publish("v1")
    (tmp_path / "demo.secrets").symlink_to("..data/demo.secrets")
    settings = DemoSettings()
    read, switched = Path.read_text, []

    def read_then_switch(self: Path, *args: Any, **kwargs: Any) -> str:
        out = read(self, *args, **kwargs)
        if self.name == "database_user" and not switched:
            switched.append(True)
            publish("v2")
            shutil.rmtree(tmp_path / "..v1")
        return out

    monkeypatch.setattr(Path, "read_text", read_then_switch)
    login = settings.database_login()
    assert switched and login is not None
    assert (login.user, login.password.get_secret_value()) == ("user-v2", "password-v2")


def test_redis_login_is_read_the_same_way(mounted: Path) -> None:
    settings = DemoSettings()
    assert settings.redis_login() is None, "没挂 Redis 账号就用地址里写的"
    (mounted / "demo.secrets/redis_user").write_text("demo\n")
    (mounted / "demo.secrets/redis_password").write_text("r1\n")
    assert settings.redis_login() == ("demo", "r1")
    (mounted / "demo.secrets/redis_password").write_text("r2\n")
    assert settings.redis_login() == ("demo", "r2")


def test_without_a_secret_the_address_is_used_as_is() -> None:
    settings = DemoSettings()
    assert settings.database_login() is None
    assert settings.database_dsn() == settings.database_url


async def test_new_connections_use_the_current_login(monkeypatch: pytest.MonkeyPatch) -> None:
    from atlas_servicekit.settings import Login

    logins = [Login("demo_a", SecretStr("p1"))]
    monkeypatch.setattr(DemoSettings, "database_login", lambda _self: logins[-1])
    engine = make_engine(DemoSettings(), DemoSettings().database_url)
    opened: list[dict[str, Any]] = []
    event.listen(engine.sync_engine, "do_connect", lambda *a: opened.append(dict(a[3])))
    try:
        async with engine.connect():
            logins.append(Login("demo_b", SecretStr("p2")))
            async with engine.connect():
                pass
        assert [(c["user"], c["password"]) for c in opened] == [("demo_a", "p1"), ("demo_b", "p2")]
        shown = opened[0]["server_settings"]["application_name"]
        assert shown == f"demo@{socket.gethostname()}"[:63], "库里看得到连接是哪个副本的"
        limit = REGISTRY.get_sample_value("db_pool_connections_limit")
        assert limit is not None and limit >= 15
    finally:
        await engine.dispose()


async def test_a_request_is_one_transaction() -> None:
    engine = make_engine(DemoSettings(), DemoSettings().database_url)
    sessions = make_sessions(engine)
    demo = Table("kit_demo", MetaData(), Column("n", Integer))
    try:
        with pytest.raises(RuntimeError):
            async with transaction(sessions) as session:
                await session.execute(insert(demo).values(n=1))
                raise RuntimeError
        assert engine.sync_engine.pool.checkedout() == 0, "失败了连接也要马上还回去"  # type: ignore[attr-defined]
        async with transaction(sessions) as session:
            await session.execute(insert(demo).values(n=2))
        async with engine.connect() as c:
            assert (await c.scalars(select(demo.c.n))).all() == [2]
    finally:
        await engine.dispose()


def test_times_are_utc_on_both_sides() -> None:
    column = UTCDateTime()
    noon = datetime(2026, 12, 23, 12, tzinfo=timezone(timedelta(hours=8)))
    stored = column.process_bind_param(noon, mysql.dialect())
    assert stored == datetime(2026, 12, 23, 4)
    assert column.process_result_value(stored, mysql.dialect()) == noon
    assert column.process_bind_param(noon, postgresql.dialect()) == noon
    naive = datetime(2026, 12, 23, 4)
    assert column.process_bind_param(naive, postgresql.dialect()) == noon
    assert column.process_result_value(None, postgresql.dialect()) is None


class _Schema:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def migrate(self, url: str, revision: str = "head", *, after: Any = None) -> None:
        self.calls.append(("migrate", url, revision))

    def require_current(self, url: str) -> None:
        self.calls.append(("require_current", url))


def _service(settings: Any = DemoSettings) -> tuple[Service[DemoSettings], _Schema]:
    schema = _Schema()
    service = Service[DemoSettings](
        "demo",
        settings=settings,
        schema=schema,  # type: ignore[arg-type]
        keys=lambda _: param_keys(DemoSettings),
    )
    return service, schema


def test_migrate_logs_in_with_the_mounted_account(mounted: Path) -> None:
    service, schema = _service()
    assert service.main(["migrate"]) == 0
    assert schema.calls == [("migrate", DemoSettings().database_dsn(), "head")]


def test_migrate_uses_its_own_account_when_mounted(mounted: Path) -> None:
    folder = mounted.parent / "atlas-migrate"
    folder.mkdir()
    (folder / "username").write_text("demo_migrate")
    (folder / "password").write_text("m1")
    try:
        service, schema = _service()
        assert service.main(["migrate"]) == 0
    finally:
        shutil.rmtree(folder)
    assert schema.calls == [
        ("migrate", "postgresql+asyncpg://demo_migrate:m1@db:5432/demo", "head")
    ]
    assert "demo_a" in DemoSettings().database_dsn(), "平时还是运行账号"


def test_config_never_shows_secrets(mounted: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (mounted / "demo.yaml").write_text("database_url: postgresql+asyncpg://u:hunter2@db/demo\n")
    (mounted / "demo.secrets/api_key").write_text("hunter3")
    service, _ = _service()
    assert service.main(["config"]) == 0
    shown = capsys.readouterr().out
    assert "hunter" not in shown and "p@ss" not in shown
    assert json.loads(shown)["database_url"] == "postgresql+asyncpg://u:***@db/demo"
    assert "log_level" not in json.loads(shown), "系统参数不在启动配置里"


def test_a_wrong_setting_refuses_to_start_without_repeating_the_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ATLAS_DEMO_HTTP_PORT", "hunter2")
    logging.getLogger().handlers.clear()
    service, _ = _service()
    assert service.main(["migrate"]) == 1
    err = capsys.readouterr().err
    assert "起不来" in err and "http_port" in err and "hunter2" not in err


def test_serve_checks_the_schema_before_building_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    from atlas_servicekit import service as module

    service, schema = _service(lambda: DemoSettings(metrics_port=0))
    order: list[Any] = schema.calls
    monkeypatch.setattr(module, "preload", lambda *_: order.append(("preload",)))
    monkeypatch.setattr(module, "run_server", lambda app, **kw: order.append((app, kw)))

    @service.server(options=lambda s: {"graceful_s": 70})
    def serve() -> str:
        order.append(("build",))
        return "app"

    assert service.main(["serve"]) == 0
    assert [x[0] for x in order] == ["require_current", "preload", "build", "app"]
    options = order[-1][1]
    assert options["port"] == 8999 and options["graceful_s"] == 70
    assert options["access_log"] is False and options["log_config"] is None


def test_own_commands_print_results_apart_from_logs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from atlas_servicekit import service as module

    monkeypatch.setattr(module, "preload", lambda *_: None)
    service, schema = _service()

    @service.command("greet", help="打招呼", args=lambda p: p.add_argument("--name"))
    def greet(args: Any) -> int:
        logging.getLogger("atlas_demo").info("在打招呼")
        print(f"你好 {args.name}")
        return 3

    assert service.main(["greet", "--name", "甲"]) == 3
    out = capsys.readouterr()
    assert out.out == "你好 甲\n" and "在打招呼" in out.err
    assert schema.calls == [], "一次性的命令不核对库的版本"


def test_a_taken_metrics_port_does_not_stop_the_service(caplog: pytest.LogCaptureFixture) -> None:
    with socket.socket() as taken:
        taken.bind(("0.0.0.0", 0))
        taken.listen()
        assert serve_metrics(taken.getsockname()[1], WHO) is False
    assert "开不了" in caplog.text
    labels = {"service": "demo", "process": "serve", "version": "20261223-abc"}
    assert REGISTRY.get_sample_value("atlas_service_info", labels) == 1


def test_metrics_are_served_without_looking_up_the_host_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(socket, "getfqdn", lambda *_: pytest.fail("不该查"))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert serve_metrics(port, WHO) is True
    page = httpx.get(f"http://127.0.0.1:{port}/metrics", trust_env=False).text
    assert 'atlas_service_info{process="serve",service="demo"' in page


def test_background_jobs_show_up() -> None:
    class Run:
        type = "demo.sync"
        consecutive_failures = 2
        last_success_at = datetime(2026, 12, 23, tzinfo=UTC)

    class Jobs:
        def metrics(self) -> list[Any]:
            return [Run()]

    jobs = Jobs()
    watch_jobs(jobs)
    job = {"job": "demo.sync"}
    assert REGISTRY.get_sample_value("job_consecutive_failures", job) == 2
    at = REGISTRY.get_sample_value("job_last_success_timestamp_seconds", job)
    assert at == Run.last_success_at.timestamp()


def test_texts_in_a_json_column_can_still_be_translated() -> None:
    column = SpokenJSON()
    dialect = postgresql.dialect()
    saved = column.process_bind_param({"hits": [t("field.required")]}, dialect)
    assert json.dumps(saved, ensure_ascii=False).count("必填") == 1
    back = column.process_result_value(saved, dialect)
    assert back == {"hits": ["必填"]}
    assert localize_all(back, "en-US") == {"hits": ["Required"]}
    assert isinstance(column.dialect_impl(dialect).impl_instance, postgresql.JSONB)


def test_a_saved_reason_can_still_be_translated() -> None:
    class Row:
        error: str | None = None
        error_text: dict[str, Any] | None = None
        problem = SpokenText("error", "error_text", most=6)

    row = Row()
    row.problem = t("field.required")
    assert row.error == "必填"
    assert localize(row.problem or "", "en-US") == "Required"
    row.problem = "对方的原话很长很长"
    assert (row.problem, row.error_text) == ("对方的原话很", None)
    row.problem = None
    assert (row.error, row.error_text) == (None, None)
