from __future__ import annotations

import system
from mitmproxy.tls import ClientHelloData


def tls_clienthello(data: ClientHelloData) -> None:
    host = data.client_hello.sni
    if host and (_from_browser(data) or not _bound(host.rstrip(".").lower())):
        data.ignore_connection = True


def _from_browser(data: ClientHelloData) -> bool:
    return any(c & 0x0F0F == 0x0A0A and c >> 8 == c & 0xFF for c in data.client_hello.cipher_suites)


def _bound(host: str) -> bool:
    try:
        vault = system._load_active_vault_shared()
    except system.ActiveVaultLookupError:
        return True
    if vault is None:
        return False
    patterns = [p for binding in vault.bindings for p in binding["match"]["hosts"]]
    return any(system._host_matches(host, p)[0] for p in patterns)
