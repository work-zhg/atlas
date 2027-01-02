from __future__ import annotations

from urllib.parse import urlsplit

from ..errors import ConnectFailed
from ..i18n import t
from ..upstream import ConnectProblem, NotConnected

__all__ = ["connect_failed", "failing_text", "host_of"]


def host_of(address: str) -> str:
    return urlsplit(address if "://" in address else f"//{address}").hostname or address


def _words(problem: ConnectProblem, host: str, said: str) -> tuple[str, str]:
    match problem:
        case ConnectProblem.HOST_UNKNOWN:
            return t("connect.unreachable", host=host), t("connect.hostUnknownHint")
        case ConnectProblem.NOT_ALLOWED:
            return t("connect.notAllowed"), t("connect.notAllowedHint", host=host)
        case ConnectProblem.LOGIN_REQUIRED:
            return t("connect.loginRequired"), t("connect.loginRequiredHint")
        case ConnectProblem.CREDENTIAL_REJECTED:
            return t("connect.credentialRejected"), t("connect.credentialRejectedHint")
        case ConnectProblem.NOT_MCP:
            return t("connect.notMcp"), t("connect.notMcpHint")
        case ConnectProblem.NOT_API_DOCUMENT:
            return t("connect.notDocument"), t("connect.notDocumentHint", reason=said)
        case ConnectProblem.BAD_DESCRIPTOR:
            return t("connect.badDescriptor"), said
        case ConnectProblem.BASE_URL_MISSING:
            return t("connect.baseUrlMissing"), t("connect.baseUrlMissingHint")
        case ConnectProblem.NO_REFLECTION:
            return t("connect.noReflection"), t("connect.noReflectionHint")
        case ConnectProblem.SERVICE_ERROR:
            return t("connect.serviceError"), said
        case ConnectProblem.UNREACHABLE:
            return t("connect.unreachable", host=host), t("connect.unreachableHint", reason=said)


def connect_failed(exc: NotConnected, address: str) -> ConnectFailed:
    title, hint = _words(exc.problem, host_of(address), exc.args[0])
    auth = exc.auth if exc.problem is ConnectProblem.LOGIN_REQUIRED else None
    return ConnectFailed(title, problem=exc.problem, hint=hint, auth=auth)


def failing_text(problem: ConnectProblem | None) -> str:
    if problem is ConnectProblem.CREDENTIAL_REJECTED:
        return t("connect.credentialRejected")
    if problem is ConnectProblem.LOGIN_REQUIRED:
        return t("connect.loginRequired")
    return t("connect.serviceUnreachable")
