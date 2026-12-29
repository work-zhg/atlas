from __future__ import annotations

import argparse
import asyncio
import contextlib
import getpass
import logging
import shutil
import signal
import sys
import time
import urllib.request

from atlas_base.context import speaking
from atlas_base.texts import localize, said

from . import __version__
from .audit import AuditLog
from .browser import BrowserDesk, BrowserEnv, DaemonLauncher
from .config import LocalPolicy, Paths
from .control import ControlServer, ask
from .credentials import CredentialStore
from .files import FileDesk
from .i18n import computer_locale, t
from .link import Connector, Fatal, ReportBuilder, gateway_url, pair
from .session import SessionHost

__all__ = ["main"]

OK, BAD = "✓", "✗"


def _say(text: str, mark: str = "", *, wrong: bool = False) -> None:
    told = localize(text)
    print(f"{mark} {told}" if mark else told, file=sys.stderr if wrong else sys.stdout)


def _store(paths: Paths) -> CredentialStore:
    return CredentialStore(paths.device)


def cmd_pair(args: argparse.Namespace, paths: Paths) -> int:
    paths.ensure()
    policy = LocalPolicy.load(paths.config)
    code = args.code or input(localize(t("pair.askCode"))).strip()
    gateway = args.gateway or gateway_url(args.server)
    try:
        cred = pair(gateway, code, ReportBuilder(policy).build())
    except (Fatal, ConnectionError) as exc:
        _say(said(exc), BAD, wrong=True)
        return 1
    _store(paths).save(cred)
    _say(t("pair.done", user=getpass.getuser(), device=cred.name or t("pair.thisComputer")), OK)
    _say(t("pair.tokenSaved", path=paths.device), OK)
    _say(t("pair.next"), " ")
    return 0


async def _run(paths: Paths) -> int:
    cred = _store(paths).load()
    if cred is None:
        _say(t("run.notPaired"), BAD, wrong=True)
        return 1
    paths.ensure()
    policy = LocalPolicy.load(paths.config)
    audit = AuditLog(paths.audit)
    browser = BrowserDesk(policy, paths, audit)
    host = SessionHost(policy, paths, audit, extra_env=browser.cli_env)
    host.bridges.kill_stale()
    desk = FileDesk(policy, audit)
    connector = Connector(
        cred,
        ReportBuilder(policy, browser=browser.report),
        on_session=host.on_session,
        on_file=desk.on_file,
        on_browser=browser.on_browser,
        on_view=browser.on_view,
    )
    control = ControlServer(
        paths.socket, host, connector, device=cred.name or cred.device_uuid, browser=browser
    )
    await control.start()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    async def reap() -> None:
        while True:
            await asyncio.sleep(60)
            for thread in await host.bridges.reap_idle():
                audit.record(t("log.idleStopped"), thread)
            with contextlib.suppress(Exception):
                await browser.tick()

    device = cred.name or cred.device_uuid
    _say(t("run.started", version=__version__, device=device), OK)
    run = asyncio.create_task(connector.run())
    reaper = asyncio.create_task(reap())
    waiter = asyncio.create_task(stop.wait())
    code = 0
    try:
        done, _ = await asyncio.wait({run, waiter}, return_when=asyncio.FIRST_COMPLETED)
        if run in done and (failed := run.exception()) is not None:
            _say(said(failed), BAD, wrong=True)
            code = 1
    finally:
        reaper.cancel()
        await connector.stop()
        run.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await run
        await host.shutdown()
        with contextlib.suppress(Exception):
            await browser.shutdown()
        await control.close()
        _say(t("run.exited"))
    return code


def cmd_status(paths: Paths) -> int:
    status = asyncio.run(ask(paths.socket, {"cmd": "status"}))
    if status is None:
        _say(t("status.notRunningHint"))
        return 1
    _say(t("status.device", device=status["device"], state=status["state"]))
    sessions = status["sessions"]
    _say(t("status.sessions", count=len(sessions)))
    for s in sessions:
        age = int((time.time() - s["started_at"]) // 60)
        mark = localize(t("status.attached") if s["attached"] else t("status.idle"))
        lasted = localize(t("status.minutes", count=age))
        print(f"  {s['thread'][:8]}  {s['cli_type']:<12} {s['project']:<40} {mark}  {lasted}")
    return 0


def cmd_stop(args: argparse.Namespace, paths: Paths) -> int:
    result = asyncio.run(ask(paths.socket, {"cmd": "stop", "thread": args.thread}))
    if result is None:
        _say(t("status.notRunning"))
        return 1
    if not result.get("stopped"):
        _say(t("stop.noMatch", prefix=args.thread), BAD)
        return 1
    for thread in result["stopped"]:
        _say(t("stop.done", thread=thread), OK)
    return 0


def cmd_log(args: argparse.Namespace, paths: Paths) -> int:
    for line in AuditLog(paths.audit).tail(args.n):
        print(line)
    return 0


def cmd_doctor(paths: Paths) -> int:
    policy = LocalPolicy.load(paths.config)
    ok = True
    _say(t("doctor.version", version=__version__), OK)
    node = shutil.which("node")
    _say(t("doctor.node", path=node) if node else t("doctor.noNode"), OK if node else BAD)
    report = ReportBuilder(policy).build()
    for name, cli in policy.clis.items():
        if name in report["clis"]:
            version = report["clis"][name] or t("doctor.installed")
            _say(t("doctor.cli", name=name, version=version, command=" ".join(cli.command)), OK)
        else:
            ok = False
            _say(t("doctor.noCli", name=name, command=cli.command[0]), BAD)
            if cli.install:
                _say(t("doctor.fixCli", command=cli.install), " ")
    for raw, real in zip(policy.allowed_roots, policy.roots(), strict=True):
        found = real.is_dir()
        text = t("doctor.root", path=raw) if found else t("doctor.noRoot", path=raw)
        _say(text, OK if found else BAD)
    browser = BrowserDesk(policy, paths, AuditLog(paths.audit)).report()
    if browser["installed"]:
        state = t("doctor.browserUp") if browser["running"] else t("doctor.browserDown")
        view = t("browser.viewOn") if browser["remote_view"] else t("browser.viewOff")
        _say(t("doctor.browser", version=browser["version"], state=state, view=view), OK)
    else:
        _say(t("doctor.noBrowser", missing=browser["missing"]), "-")
    cred = _store(paths).load()
    if cred is None:
        _say(t("doctor.notPaired"), BAD)
        return 1
    try:
        with urllib.request.urlopen(cred.gateway + "/healthz", timeout=10):
            _say(t("doctor.reachable", address=cred.gateway), OK)
    except OSError as exc:
        ok = False
        _say(t("doctor.unreachable", address=cred.gateway, reason=exc), BAD)
    return 0 if ok else 1


def cmd_config(paths: Paths) -> int:
    LocalPolicy.load(paths.config)
    print(f"# {paths.config}")
    print(paths.config.read_text(encoding="utf-8"))
    return 0


def cmd_unpair(paths: Paths) -> int:
    _store(paths).clear()
    _say(t("unpair.done"), OK)
    return 0


def cmd_browser(args: argparse.Namespace, paths: Paths) -> int:
    from .install import BrowserInstaller, InstallFailed

    paths.ensure()
    policy = LocalPolicy.load(paths.config)
    env = BrowserEnv(paths, policy)
    desk = BrowserDesk(policy, paths, AuditLog(paths.audit))
    if args.action == "install":
        try:
            BrowserInstaller(env, browserd=args.browserd, system=not args.no_system).install()
        except InstallFailed as exc:
            _say(said(exc), BAD, wrong=True)
            return 1
        report = desk.report()
        if not report["installed"]:
            _say(t("install.stillMissing", missing=report["missing"]), BAD, wrong=True)
            return 1
        _say(t("install.done", version=report["version"]), OK)
        _say(t("install.restart"), " ")
        return 0
    if args.action == "status":
        report = desk.report()
        if report["installed"]:
            _say(t("browser.installed"))
        else:
            _say(t("browser.notInstalled", missing=report["missing"]))
        _say(t("browser.version", version=report["version"] or "-"))
        _say(t("browser.running") if report["running"] else t("browser.stopped"))
        view = t("browser.viewOn") if report["remote_view"] else t("browser.viewOff")
        _say(t("browser.view", view=view, path=paths.config))
        print(f"profile    {env.root / 'profile'}")
        return 0
    stopped = asyncio.run(DaemonLauncher(env).stop())
    if args.action == "stop":
        _say(t("browser.closed"), OK) if stopped else _say(t("browser.wasNotRunning"))
        return 0
    if not args.yes:
        answer = input(localize(t("browser.askReset"))).strip().lower()
        if answer not in ("y", "yes"):
            return 1
    shutil.rmtree(env.root / "profile", ignore_errors=True)
    for name in ("sessions", "screens.json", "takeovers"):
        target = env.root / name
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        else:
            target.unlink(missing_ok=True)
    AuditLog(paths.audit).record(t("log.signinsCleared"), str(env.root / "profile"))
    _say(t("browser.reset"), OK)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="atlas-connect", description=localize(t("help.about")))
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pair", help=localize(t("help.pair")))
    p.add_argument("server", nargs="?", default="", help=localize(t("help.server")))
    p.add_argument("--code")
    p.add_argument("--gateway", help=localize(t("help.gateway")))
    sub.add_parser("run", help=localize(t("help.run")))
    sub.add_parser("status", help=localize(t("help.status")))
    s = sub.add_parser("stop", help=localize(t("help.stop")))
    s.add_argument("thread", help=localize(t("help.thread")))
    lg = sub.add_parser("log", help=localize(t("help.log")))
    lg.add_argument("-n", type=int, default=50)
    sub.add_parser("doctor", help=localize(t("help.doctor")))
    sub.add_parser("config", help=localize(t("help.config")))
    sub.add_parser("unpair", help=localize(t("help.unpair")))
    browser = sub.add_parser("browser", help=localize(t("help.browser")))
    br = browser.add_subparsers(dest="action", required=True)
    inst = br.add_parser("install", help=localize(t("help.browserInstall")))
    inst.add_argument("--browserd", help=localize(t("help.browserd")))
    inst.add_argument("--no-system", action="store_true", help=localize(t("help.noSystem")))
    br.add_parser("status", help=localize(t("help.browserStatus")))
    br.add_parser("stop", help=localize(t("help.browserStop")))
    reset = br.add_parser("reset", help=localize(t("help.browserReset")))
    reset.add_argument("--yes", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with speaking(computer_locale()):
        return _command(_parser().parse_args(argv), Paths.default())


def _command(args: argparse.Namespace, paths: Paths) -> int:
    if args.command == "pair":
        if not (args.server or args.gateway):
            _say(t("pair.needAddress"), BAD, wrong=True)
            return 2
        return cmd_pair(args, paths)
    if args.command == "run":
        return asyncio.run(_run(paths))
    if args.command == "status":
        return cmd_status(paths)
    if args.command == "stop":
        return cmd_stop(args, paths)
    if args.command == "log":
        return cmd_log(args, paths)
    if args.command == "doctor":
        return cmd_doctor(paths)
    if args.command == "config":
        return cmd_config(paths)
    if args.command == "unpair":
        return cmd_unpair(paths)
    if args.command == "browser":
        return cmd_browser(args, paths)
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
