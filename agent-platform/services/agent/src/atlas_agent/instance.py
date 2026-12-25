from __future__ import annotations

import os
import secrets
import socket
from functools import lru_cache

from .settings import get_settings


@lru_cache
def instance_id() -> str:
    configured = get_settings().instance_id.strip()
    if configured:
        return configured
    host = socket.gethostname() or "atlas"
    return f"{host}-{os.getpid()}-{secrets.token_hex(3)}"[:64]
