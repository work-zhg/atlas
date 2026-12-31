from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml
from playwright.sync_api import Browser, BrowserContext, Page, expect, sync_playwright

from .api import Api
from .browser import PageProblems, Screens, StaticCache, sign_in_page
from .cluster import Cluster
from .company import Company, Person, platform_api, sign_in
from .config import Config
from .db import Database
from .desk import Desk
from .language import LANGUAGE
from .load import Server, Stats, keep

UNWRITTEN = pytest.StashKey[list[str]]()
VIEWPORT = {"width": 1440, "height": 900}

expect.set_options(timeout=10_000)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--smoke", action="store_true", help="只跑冒烟用例")


def smoke_ids(config: pytest.Config) -> set[str]:
    return {
        case["id"]
        for path in config.rootpath.parent.glob("cases/*/*.yaml")
        for case in yaml.safe_load(path.read_text(encoding="utf-8"))
        if case.get("smoke")
    }


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if not config.getoption("--smoke"):
        return
    wanted, written, left = smoke_ids(config), set(), []
    for item in items:
        marker = item.get_closest_marker("case")
        if marker and marker.args[0] in wanted:
            written.add(marker.args[0])
        else:
            left.append(item)
    config.hook.pytest_deselected(items=left)
    items[:] = [item for item in items if item not in left]
    config.stash[UNWRITTEN] = sorted(wanted - written)


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    if missing := config.stash.get(UNWRITTEN, []):
        terminalreporter.write_line(f"冒烟用例里没有跑到的：{'、'.join(missing)}", yellow=True)


@dataclass
class Companies:
    config: Config
    _known: dict[str, Company] = field(default_factory=dict)

    def __getitem__(self, label: str) -> Company:
        if label not in self._known:
            self._known[label] = Company.load(self.config.company_file(label))
        return self._known[label]


@pytest.fixture(scope="session")
def config() -> Config:
    return Config.load()


@pytest.fixture(scope="session")
def db(config: Config) -> Database:
    return Database(config)


@pytest.fixture(scope="session")
def companies(config: Config) -> Companies:
    return Companies(config)


@pytest.fixture(scope="session")
def api_as(config: Config) -> Iterator[Callable[[Company, str], Api]]:
    opened: dict[tuple[str, str, str], Api] = {}

    def get(company: Company, who: str) -> Api:
        key = (company.code, who, company.people[who].password)
        if key not in opened:
            opened[key] = sign_in(config, company, who)
        return opened[key]

    yield get
    for api in opened.values():
        api.close()


@pytest.fixture(scope="session")
def run_mark() -> str:
    return time.strftime("%H%M%S")


@pytest.fixture(scope="session")
def browser(config: Config) -> Iterator[Browser]:
    with sync_playwright() as playwright:
        where: dict[str, Any] = (
            {"executable_path": config.chromium} if config.chromium else {"channel": "chrome"}
        )
        browser = playwright.chromium.launch(
            args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"], **where
        )
        yield browser
        browser.close()


@pytest.fixture
def case_id(request: pytest.FixtureRequest) -> str:
    return request.node.get_closest_marker("case").args[0]


def report_folder(config: Config, pytestconfig: pytest.Config) -> Path:
    return config.report_dir / pytestconfig.rootpath.parents[1].name


@pytest.fixture
def screens(config: Config, pytestconfig: pytest.Config, case_id: str) -> Screens:
    return Screens(report_folder(config, pytestconfig), case_id)


@pytest.fixture
def new_context(browser: Browser, config: Config) -> Iterator[Callable[..., BrowserContext]]:
    opened: list[BrowserContext] = []
    static = StaticCache(Path(config.work_dir) / "static")

    def make(
        viewport: dict[str, int] | None = None, cached: bool = True, **more: Any
    ) -> BrowserContext:
        context = browser.new_context(
            viewport=viewport or VIEWPORT, locale=LANGUAGE, timezone_id="Asia/Shanghai", **more
        )
        context.set_default_timeout(12_000)
        context.set_default_navigation_timeout(40_000)
        if cached:
            context.route(StaticCache.pattern, static.serve)
        opened.append(context)
        return context

    yield make
    for context in opened:
        context.close()


@pytest.fixture
def page_as(
    config: Config, new_context: Callable[..., BrowserContext]
) -> Callable[[Company, str, str], Page]:
    def get(company: Company, who: str, path: str) -> Page:
        person = company.people[who]
        return sign_in_page(new_context(), f"{config.base_url}{path}", company.code, person)

    return get


@pytest.fixture(scope="session")
def ops(config: Config) -> Iterator[Api]:
    api = platform_api(config)
    yield api
    api.close()


@pytest.fixture(scope="session")
def cluster(config: Config) -> Cluster:
    return Cluster(config)


@pytest.fixture
def server(config: Config) -> Iterator[Server]:
    watched = Server(config)
    yield watched
    watched.close()
    assert watched.fine, f"到了停止条件：{watched.trouble}"


@pytest.fixture
def stats() -> Stats:
    return Stats()


@pytest.fixture
def kept(config: Config, pytestconfig: pytest.Config, case_id: str) -> Callable[[Any], None]:
    return lambda found: keep(report_folder(config, pytestconfig), case_id, found)


@pytest.fixture
def console(config: Config, new_context: Callable[..., BrowserContext]) -> Callable[..., Page]:
    person = Person(config.platform_account, config.platform_password)

    def get(path: str, **more: Any) -> Page:
        url = f"{config.base_url}{path}"
        return sign_in_page(new_context(**more), url, config.platform_tenant, person)

    return get


@pytest.fixture
def desk(config: Config, ops: Api, db: Database, case_id: str, tmp_path: Path) -> Iterator[Desk]:
    mark = f"{case_id.replace('-', '').lower()}{time.strftime('%H%M%S')}"
    made = Desk(config, ops, db, mark, tmp_path)
    yield made
    left = made.close_all()
    assert left == [], f"临时企业没有关掉：{left}"


@pytest.fixture
def watch() -> Iterator[Callable[..., PageProblems]]:
    watched: list[tuple[PageProblems, tuple[str, ...]]] = []

    def start(page: Page, *allowed: str) -> PageProblems:
        problems = PageProblems(page)
        watched.append((problems, allowed))
        return problems

    yield start
    left = [
        p
        for problems, allowed in watched
        for p in problems.found
        if not any(re.search(a, p) for a in allowed)
    ]
    assert left == [], f"页面上有没料到的报错：{left}"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item) -> Iterator[None]:
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" or not report.failed:
        return
    marker = item.get_closest_marker("case")
    make = item.funcargs.get("new_context")
    config = item.funcargs.get("config")
    if not (marker and make and config):
        return
    contexts = next(c.cell_contents for c in make.__closure__ if isinstance(c.cell_contents, list))
    folder = report_folder(config, item.config)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{marker.args[0]}-失败.txt").write_text(report.longreprtext)
    shots = Screens(folder, f"{marker.args[0]}-失败")
    for context in contexts:
        for page in context.pages:
            shots.take(page, "当时的页面")
