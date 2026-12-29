from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

_ADDON = Path(__file__).resolve().parents[2] / "docker/egress/commands_only.py"
_GIT = [0x1302, 0x1303, 0x1301]
_CHROMIUM = [0x5A5A, 0x1301, 0x1302]


class _LookupError(Exception):
    pass


class _System(ModuleType):
    ActiveVaultLookupError = _LookupError

    def __init__(self, hosts: list[str] | None, *, broken: bool = False) -> None:
        super().__init__("system")
        self.hosts, self.broken = hosts, broken

    def _load_active_vault_shared(self) -> Any:
        if self.broken:
            raise _LookupError
        if self.hosts is None:
            return None
        return SimpleNamespace(bindings=[{"match": {"hosts": [h]}} for h in self.hosts])

    @staticmethod
    def _host_matches(host: str, pattern: str) -> tuple[bool, int]:
        if pattern.startswith("*."):
            return host.endswith(pattern[1:]), 1
        return host == pattern, 2


def _untouched(
    monkeypatch: pytest.MonkeyPatch, system: _System, host: str | None, suites: list[int]
) -> bool:
    tls = ModuleType("mitmproxy.tls")
    tls.ClientHelloData = object  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "mitmproxy", ModuleType("mitmproxy"))
    monkeypatch.setitem(sys.modules, "mitmproxy.tls", tls)
    monkeypatch.setitem(sys.modules, "system", system)
    spec = importlib.util.spec_from_file_location("commands_only", _ADDON)
    assert spec is not None and spec.loader is not None
    addon = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(addon)
    data = SimpleNamespace(
        client_hello=SimpleNamespace(sni=host, cipher_suites=suites),
        ignore_connection=False,
    )
    addon.tls_clienthello(data)
    return data.ignore_connection


def test_commands_get_the_token_on_bound_sites_only(monkeypatch: pytest.MonkeyPatch) -> None:
    vault = _System(["git.example.com", "*.corp.example.com"])
    assert not _untouched(monkeypatch, vault, "git.example.com", _GIT)
    assert not _untouched(monkeypatch, vault, "GIT.example.com.", _GIT)
    assert not _untouched(monkeypatch, vault, "pypi.corp.example.com", _GIT)
    assert _untouched(monkeypatch, vault, "www.example.com", _GIT)
    assert _untouched(monkeypatch, _System(None), "git.example.com", _GIT)


def test_a_web_page_never_gets_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    vault = _System(["git.example.com"])
    assert _untouched(monkeypatch, vault, "git.example.com", _CHROMIUM)
    assert not _untouched(monkeypatch, vault, "git.example.com", [0x5A6A, 0x1301])


def test_an_unknown_state_is_left_to_the_upstream_script(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = _System(None, broken=True)
    assert not _untouched(monkeypatch, broken, "git.example.com", _GIT)
    assert _untouched(monkeypatch, broken, "git.example.com", _CHROMIUM)
    assert not _untouched(monkeypatch, _System([]), None, _GIT)
