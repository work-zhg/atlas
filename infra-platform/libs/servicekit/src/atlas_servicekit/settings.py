"""每个服务的 Settings 都有的几项。

    class ReportSettings(ServiceSettings):
        config_name = "report"                                   # 配置文件 report.yaml
        model_config = SettingsConfigDict(env_prefix="ATLAS_REPORT_")
        http_port: int = 8130
        database_url: str = "postgresql+asyncpg://…"

读配置的规矩（先后、写错就报错、机密从挂载文件读）在 atlas_appconfig 的 config_file.py。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from atlas_appconfig import AppSettings, config_dir, param
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict
from sqlalchemy import make_url

__all__ = ["LogLevel", "Login", "ServiceSettings", "repo_root"]

#: 迁移账号的口令挂在哪（只有迁移的容器挂）。和配置目录并排，不在里面：常驻的容器碰不到它
_MIGRATE_DIR = "atlas-migrate"

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


def repo_root() -> Path | None:
    """本机开发时的仓库根；镜像里没有仓库，返回 None。"""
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
        """现在该用哪个账号连库。

        ★ 每次都重新读文件：换口令时 Secret 改了，挂载的文件约一分钟内跟着变。"""
        return self._login("database_user", "database_password")

    def redis_login(self) -> tuple[str, str] | None:
        """现在该用哪个账号连 Redis：交给 atlas_redis 的 RedisConfig.login。同上，每次现读。"""
        return self.login_pair("redis_user", "redis_password")

    def login_pair(self, user_field: str, password_field: str) -> tuple[str, str] | None:
        """现在该用的账号和口令。两个参数是设置项的名字，也是挂载的文件名。同上，每次现读。"""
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
        """带上账号口令的完整地址：给命令行这种用完就断的连接。

        长期开着的连接池用 db.make_engine。"""
        return self._dsn(self.database_login())

    def migration_dsn(self) -> str:
        """升级库用的地址。集群里是单独的迁移账号：只有它能建表、改表，平时跑的账号只能读写数据。

        没挂迁移账号（本机开发、测试）就和平时一样。"""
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
    """★ 先认准目录的真实位置再读两个文件：K8s 更新挂载是把一个软链接指到新目录，两次都经软链接读，
    正好赶上切换就会读到「旧账号配新口令」。读到一半旧目录被删了，重来一次读到的就是新的。"""
    for _ in range(3):
        real = _current(folder)
        try:
            user = (real / user_file).read_text(encoding="utf-8").strip()
            password = (real / password_file).read_text(encoding="utf-8").strip()
        except NotADirectoryError:
            return None
        except FileNotFoundError:
            if _current(folder) == real:  # 不是正在换，就是没挂
                return None
            continue
        return Login(user, SecretStr(password)) if user else None
    return None


def _current(folder: Path) -> Path:
    data = folder / "..data"  # 整个卷就是一个 Secret 时，软链接在目录里面
    return (data if data.exists() else folder).resolve()
