from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from atlas_appconfig import ConfigFileError, ConfigKey, deploy_fields, params_command, preload
from atlas_base import AppError
from atlas_lifecycle import SchemaBehind, ServiceSchema, raise_open_files
from atlas_lifecycle import serve as run_server
from pydantic import ValidationError
from sqlalchemy import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import AsyncEngine

from .logs import LogFields, ServiceIdentity, apply_levels, setup_logging
from .metrics import serve_metrics
from .settings import ServiceSettings

__all__ = ["Service"]

logger = logging.getLogger(__name__)

AppFactory = Callable[[], Any]
Handler = Callable[[argparse.Namespace], "int | None"]


@dataclass(frozen=True)
class _Command:
    handler: Handler
    help: str
    arguments: Callable[[argparse.ArgumentParser], Any] | None
    resident: bool
    params: bool


class Service[S: ServiceSettings]:
    def __init__(
        self,
        name: str,
        *,
        settings: Callable[[], S],
        schema: ServiceSchema,
        keys: Callable[[S], Iterable[ConfigKey[Any]]],
        log_fields: LogFields | None = None,
        after_migrate: Callable[[AsyncEngine], Awaitable[None]] | None = None,
    ) -> None:
        self.name = name
        self.schema = schema
        self._settings = settings
        self.keys = keys
        self._log_fields = log_fields
        self._after_migrate = after_migrate
        self._commands: dict[str, _Command] = {}
        self._factory: AppFactory | None = None
        self._command("migrate", self._migrate, "升级自己的库", self._migrate_args, params=False)
        self._command(
            "params",
            self._params,
            "系统参数：list 列出声明；seed 写部署时的初始值",
            self._params_args,
            params=False,
        )
        self._command("config", self._config, "现在用的启动配置（机密显示成 ***）", params=False)
        self._command("openapi", self._openapi, "接口定义（JSON）", params=False)

    def server(
        self,
        command: str = "serve",
        *,
        help: str = "起 HTTP 服务",
        port: Callable[[S], int] | None = None,
        options: Callable[[S], Mapping[str, Any]] | None = None,
    ) -> Callable[[AppFactory], AppFactory]:
        def register(factory: AppFactory) -> AppFactory:
            def run(_: argparse.Namespace) -> None:
                settings = self._settings()
                run_server(
                    factory(),
                    host=settings.http_host,
                    port=port(settings) if port else settings.http_port,
                    **{
                        "access_log": False,
                        "log_config": None,
                        **(options(settings) if options else {}),
                    },
                )

            self._command(command, run, help, resident=True)
            if command == "serve":
                self._factory = factory
            return factory

        return register

    def command(
        self,
        name: str,
        *,
        help: str = "",
        args: Callable[[argparse.ArgumentParser], Any] | None = None,
        resident: bool = False,
        params: bool = True,
    ) -> Callable[[Handler], Handler]:
        def register(handler: Handler) -> Handler:
            self._command(name, handler, help, args, resident=resident, params=params)
            return handler

        return register

    def _command(
        self,
        name: str,
        handler: Handler,
        help: str,
        arguments: Callable[[argparse.ArgumentParser], Any] | None = None,
        *,
        resident: bool = False,
        params: bool = True,
    ) -> None:
        self._commands[name] = _Command(handler, help, arguments, resident, params)

    def main(self, argv: list[str] | None = None) -> int:
        parser = argparse.ArgumentParser(
            prog=f"python -m atlas_{self.name}",
        )
        commands = parser.add_subparsers(dest="command", required=True)
        for name, command in self._commands.items():
            sub = commands.add_parser(name, help=command.help)
            if command.arguments:
                command.arguments(sub)
        args = parser.parse_args(argv)
        try:
            return self._run(args.command, self._commands[args.command], args)
        except (ConfigFileError, SchemaBehind) as exc:
            return self._refuse(str(exc))
        except AppError as exc:
            print(f"✗ {exc.message}", file=sys.stderr)
            return 1

    def _run(self, name: str, command: _Command, args: argparse.Namespace) -> int:
        try:
            settings = self._settings()
        except ValidationError as exc:
            wrong = "；".join(
                f"{'.'.join(map(str, e['loc']))}：{e['msg']}"
                for e in exc.errors(include_input=False)
            )
            return self._refuse(f"启动配置不对：{wrong}")
        identity = ServiceIdentity.here(self.name, name)
        setup_logging(
            identity,
            settings,
            fields=self._log_fields,
            stream=sys.stdout if command.resident else sys.stderr,
        )
        if command.resident:
            logger.info(
                "启动：%s %s，版本 %s，最多同时打开 %d 个文件",
                self.name,
                name,
                identity.version,
                raise_open_files(),
            )
            self.schema.require_current(settings.database_dsn())
        if command.params:
            preload(settings, settings.database_dsn())
            apply_levels(settings)
        if command.resident:
            serve_metrics(settings.metrics_port, identity)
        return command.handler(args) or 0

    @staticmethod
    def _refuse(reason: str) -> int:
        if logging.getLogger().handlers:
            logger.error("起不来：%s", reason)
        else:
            print(f"起不来：{reason}", file=sys.stderr)
        return 1

    def migrate(self, revision: str = "head") -> None:
        self.schema.migrate(self._settings().migration_dsn(), revision, after=self._after_migrate)

    @staticmethod
    def _migrate_args(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("revision", nargs="?", default="head", help="默认到最新")

    def _migrate(self, args: argparse.Namespace) -> None:
        self.migrate(args.revision)

    @staticmethod
    def _params_args(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("action", choices=["list", "seed"])
        parser.add_argument(
            "file", nargs="?", help="seed 的初始值文件（JSON {key: 值}；- 表示标准输入）"
        )

    def _params(self, args: argparse.Namespace) -> int:
        settings = self._settings()
        return params_command(
            args.action,
            settings_cls=type(settings),
            database_url=settings.database_dsn(),
            keys=self.keys(settings),
            file=args.file,
        )

    def _config(self, _: argparse.Namespace) -> None:
        settings = self._settings()
        values = settings.model_dump(mode="json", include=set(deploy_fields(type(settings))))
        print(json.dumps({k: _hidden(v) for k, v in values.items()}, ensure_ascii=False, indent=2))

    def _openapi(self, _: argparse.Namespace) -> int:
        if self._factory is None:
            raise SystemExit("这个服务没有 serve")
        print(json.dumps(self._factory().openapi(), ensure_ascii=False, indent=2))
        return 0


def _hidden(value: Any) -> Any:
    if not isinstance(value, str) or "://" not in value:
        return value
    try:
        return make_url(value).render_as_string(hide_password=True)
    except (ArgumentError, ValueError):
        return value
