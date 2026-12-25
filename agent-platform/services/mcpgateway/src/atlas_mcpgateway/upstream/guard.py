from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from atlas_netguard import AddressBlocked, AddressError, AddressGuard, AddressPolicy

from . import UpstreamUnavailable

__all__ = ["UpstreamBlocked", "address_guard", "as_upstream_error", "upstream_errors"]


class UpstreamBlocked(UpstreamUnavailable):
    pass


def address_guard(allow_cidrs: Iterable[str] = ()) -> AddressGuard:
    return AddressGuard(AddressPolicy.of(public_only=True, allowed=allow_cidrs))


def as_upstream_error(exc: AddressError) -> UpstreamUnavailable:
    if isinstance(exc, AddressBlocked):
        return UpstreamBlocked(f"上游地址 {exc}")
    return UpstreamUnavailable(f"上游地址 {exc}")


@contextmanager
def upstream_errors() -> Iterator[None]:
    try:
        yield
    except AddressError as exc:
        raise as_upstream_error(exc) from exc
