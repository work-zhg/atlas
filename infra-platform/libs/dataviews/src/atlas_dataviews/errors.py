from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import StrEnum

from atlas_base import AppError

from .i18n import t
from .model import DataView, spoken

__all__ = [
    "ERRORS",
    "CheckFailed",
    "SqlRefused",
    "ViewDenied",
    "ViewError",
    "ViewMissing",
    "ViewNotPlatform",
    "ViewsBusy",
    "ViewsUnreadable",
    "Why",
]


class ViewError(AppError):
    pass


class SqlRefused(ViewError):
    status_code = 400

    def __init__(self, message: str, line: int = 0) -> None:
        super().__init__("VIEW_SQL_REFUSED", message, line=line)
        self.line = line


class ViewDenied(ViewError):
    status_code = 403

    def __init__(self, views: Iterable[DataView]) -> None:
        self.views = tuple(views)
        titles = [spoken(v.title) for v in self.views]
        names = [v.name for v in self.views]
        super().__init__("VIEW_DENIED", t("view.denied", views=titles), views=names)


class ViewMissing(ViewError):
    status_code = 404

    def __init__(self) -> None:
        super().__init__("VIEW_NOT_FOUND", t("view.missing"))


class ViewNotPlatform(ViewError):
    status_code = 400

    def __init__(self) -> None:
        super().__init__("VIEW_NOT_PLATFORM", t("view.notPlatform"))


class ViewsBusy(ViewError):
    status_code = 429
    retry_after_s = 5

    def __init__(self) -> None:
        super().__init__("VIEW_BUSY", t("view.busy"))


class Why(StrEnum):
    UNREACHABLE = "unreachable"
    DENIED = "denied"
    TIMEOUT = "timeout"
    TOO_BIG = "too_big"
    NO_DATA = "no_data"


_SAID = {
    Why.UNREACHABLE: t("warehouse.unreachable"),
    Why.DENIED: t("warehouse.denied"),
    Why.TIMEOUT: t("warehouse.timeout"),
    Why.TOO_BIG: t("warehouse.tooBig"),
    Why.NO_DATA: t("warehouse.noData"),
}


class ViewsUnreadable(ViewError):
    status_code = 503

    def __init__(self, why: Why) -> None:
        super().__init__("VIEW_DATA_UNAVAILABLE", _SAID[why], why=why.value)
        self.why = why

    @property
    def by_the_query(self) -> bool:
        return self.why in (Why.TIMEOUT, Why.TOO_BIG)


class CheckFailed(ViewError):
    status_code = 500

    def __init__(self) -> None:
        super().__init__("VIEW_CHECK_FAILED", t("view.checkFailed"))


ERRORS: Mapping[str, tuple[int, str]] = {
    "VIEW_BUSY": (429, "同时在查的太多，稍后再试"),
    "VIEW_CHECK_FAILED": (500, "加企业条件以后复核未通过，没有执行"),
    "VIEW_DATA_UNAVAILABLE": (503, "分析库暂时取不到数，details.why 是原因"),
    "VIEW_DENIED": (403, "没有数据视图的权限，details.views 是哪几张"),
    "VIEW_NOT_FOUND": (404, "数据视图不存在，或没有数据权限"),
    "VIEW_NOT_PLATFORM": (400, "只有平台视图能按企业筛选"),
    "VIEW_SQL_REFUSED": (400, "SQL 不能执行，见 message，details.line 是第几行"),
}
