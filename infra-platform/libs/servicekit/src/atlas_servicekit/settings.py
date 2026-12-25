from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from atlas_appconfig import AppSettings, config_dir, param
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict
from sqlalchemy import make_url

__all__ = ["LogLevel", "Login", "ServiceSettings", "repo_root"]

_MIGRATE_DIR = "atlas-migrate"

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


def repo_root() -> Path | None:
    return next((p for p in Path(__file__).resolve().parents if (p / "uv.lock").is_file()), None)


def _env_file() -> Path | None:
    root = repo_root()
    return root / ".env" if root else None


@dataclass(frozen=True)
class Login:
    user: str
    password: SecretStr


class ServiceSettings(AppSettings):
    model_config = SettingsConfigDict(env_file=_env_file(), extra="ignore")

    #: 监听的地址和端口
    http_host: str = "0.0.0.0"
    http_port: int = 8000
    #: 指标（/metrics）单独一个端口，不经 API 网关：和业务端口放一起，总有一天会被转到外网。
    #: 0 = 不开。本机同时起几个服务时会撞：后起的打一行警告，照常服务
    metrics_port: int = 9464
    #: 日志的格式：json 一件事一行，给采集器收；text 给人看；auto 输出到终端用 text，否则用 json
    log_format: Literal["auto", "json", "text"] = "auto"

    #: 连库的账号和口令。集群里由账号管理（atlas_accounts）写进 Secret、挂成文件，每次新建连接时
    #: 现读（换口令不用重启）；空 = 用 database_url 里写的（本机开发、测试）
    database_user: SecretStr | None = None
    database_password: SecretStr | None = None
    #: 连 Redis 的账号和口令，同上。不用 Redis 的服务不配
    redis_user: SecretStr | None = None
    redis_password: SecretStr | None = None

    #: 日志级别；改了几秒生效
    log_level: LogLevel = param(
        "INFO", name="log.level", description="日志级别。平时 INFO；查问题时调到 DEBUG，查完调回来"
    )
    #: 只调某个模块
    log_modules: dict[str, str] = param(
        {},
        name="log.modules",
        description='单独调某个模块，如 {"atlas_report.query": "DEBUG"}。没写的跟 log.level',
    )

    def database_login(self) -> Login | None:
        return self._login("database_user", "database_password")

    def redis_login(self) -> tuple[str, str] | None:
        return self.login_pair("redis_user", "redis_password")

    def login_pair(self, user_field: str, password_field: str) -> tuple[str, str] | None:
        login = self._login(user_field, password_field)
        return (login.user, login.password.get_secret_value()) if login else None

    def _login(self, user_field: str, password_field: str) -> Login | None:
        directory = config_dir()
        if directory is not None and self.config_name:
            folder = directory / f"{self.config_name}.secrets"
            mounted = _mounted_login(folder, user_field, password_field)
            if mounted is not None:
                return mounted
        user: SecretStr | None = getattr(self, user_field)
        password: SecretStr | None = getattr(self, password_field)
        return Login(user.get_secret_value(), password) if user and password else None

    def database_dsn(self) -> str:
        return self._dsn(self.database_login())

    def migration_dsn(self) -> str:
        directory = config_dir()
        login = None
        if directory is not None:
            login = _mounted_login(directory.parent / _MIGRATE_DIR, "username", "password")
        return self._dsn(login or self.database_login())

    def _dsn(self, login: Login | None) -> str:
        url: str = getattr(self, "database_url", "")
        if login is None or not url:
            return url
        return (
            make_url(url)
            .set(username=login.user, password=login.password.get_secret_value())
            .render_as_string(hide_password=False)
        )


def _mounted_login(folder: Path, user_file: str, password_file: str) -> Login | None:
    for _ in range(3):
        real = _current(folder)
        try:
            user = (real / user_file).read_text(encoding="utf-8").strip()
            password = (real / password_file).read_text(encoding="utf-8").strip()
        except NotADirectoryError:
            return None
        except FileNotFoundError:
            if _current(folder) == real:
                return None
            continue
        return Login(user, SecretStr(password)) if user else None
    return None


def _current(folder: Path) -> Path:
    data = folder / "..data"
    return (data if data.exists() else folder).resolve()
