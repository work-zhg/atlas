from __future__ import annotations

import logging

from atlas_dataviews import SqlRefused, ViewDenied, ViewError, ViewsBusy, ViewsUnreadable

from ..connections import DbError, DbErrorKind
from ..i18n import t
from .model import FailureCode, QueryFailure

__all__ = ["DOWN", "of_source", "of_views"]

logger = logging.getLogger(__name__)

DOWN = frozenset({DbErrorKind.UNREACHABLE, DbErrorKind.AUTH_FAILED, DbErrorKind.NO_DATABASE})


def of_views(exc: ViewError) -> QueryFailure:
    match exc:
        case ViewsBusy():
            return QueryFailure(FailureCode.BUSY, t("query.queued"))
        case ViewsUnreadable(by_the_query=True):
            return QueryFailure(FailureCode.TIMEOUT, t("query.tooMuch"))
        case ViewsUnreadable():
            return QueryFailure(FailureCode.UNREACHABLE, exc.message)
        case SqlRefused():
            return QueryFailure(
                FailureCode.METRIC_BROKEN, t("query.datasetBroken", problem=exc.message)
            )
        case ViewDenied():
            return QueryFailure(FailureCode.NO_PERMISSION, exc.message)
    return QueryFailure(FailureCode.FAILED, exc.message)


def of_source(exc: DbError, shown: str) -> QueryFailure:
    if exc.kind in (DbErrorKind.TIMEOUT, DbErrorKind.TOO_LARGE):
        return QueryFailure(FailureCode.TIMEOUT, t("query.tooMuch"))
    if exc.kind is DbErrorKind.BAD_QUERY:
        return QueryFailure(FailureCode.METRIC_BROKEN, t("query.metricFailed", problem=exc.message))
    if exc.kind in (DbErrorKind.MISSING_COLUMN, DbErrorKind.MISSING_TABLE):
        return QueryFailure(
            FailureCode.FIELD_CHANGED,
            t("query.datasetBroken", problem=exc.message),
            fields=[exc.column] if exc.column else [],
        )
    if exc.kind in DOWN:
        return QueryFailure(
            FailureCode.UNREACHABLE, t("query.sourceDown", name=shown), connection=shown
        )
    logger.warning("取数失败（%s）：%s", shown, exc.message)
    return QueryFailure(FailureCode.FAILED, t("query.failed"), reason=exc.message)
