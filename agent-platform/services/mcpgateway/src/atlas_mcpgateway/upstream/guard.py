from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from atlas_netguard import (
    AddressBlocked,
    AddressError,
    AddressGuard,
    AddressPolicy,
    AddressUnresolvable,
)

from ..i18n import t
from . import ConnectProblem, UpstreamUnavailable

__all__ = ["UpstreamBlocked", "address_guard", "as_upstream_error", "upstream_errors"]


class UpstreamBlocked(UpstreamUnavailable):
    pass


def address_guard(allow_cidrs: Iterable[str] = ()) -> AddressGuard:
    return AddressGuard(AddressPolicy.of(public_only=True, allowed=allow_cidrs))


def as_upstream_error(exc: AddressError) -> UpstreamUnavailable:
    message = t("upstream.badAddress", exc=exc)
    if isinstance(exc, AddressBlocked):
        return UpstreamBlocked(message, ConnectProblem.NOT_ALLOWED)
    if isinstance(exc, AddressUnresolvable):
        return UpstreamUnavailable(message, ConnectProblem.HOST_UNKNOWN)
    return UpstreamUnavailable(message)


@contextmanager
def upstream_errors() -> Iterator[None]:
    try:
        yield
    except AddressError as exc:
        raise as_upstream_error(exc) from exc
