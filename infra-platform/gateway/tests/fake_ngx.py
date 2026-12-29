from __future__ import annotations

import base64
import binascii
import json
import operator
import time
from collections.abc import Callable, Mapping, MutableMapping
from email.utils import formatdate
from typing import Any

import redis
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

try:
    from lupa import luajit21 as lua
except ImportError:
    from lupa import lua51 as lua

Upstream = Callable[[bytes], bytes]


class Clock:
    def __init__(self) -> None:
        self._ahead = 0.0

    def now(self) -> float:
        return time.time() + self._ahead

    def advance(self, seconds: float) -> None:
        self._ahead += seconds


class SharedDict:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._items: dict[bytes, tuple[Any, float | None]] = {}

    def _live(self, key: bytes) -> bool:
        item = self._items.get(key)
        if item and item[1] is not None and item[1] <= self._clock.now():
            del self._items[key]
            return False
        return item is not None

    def _until(self, ttl: float | None) -> float | None:
        return self._clock.now() + ttl if ttl else None

    def get(self, _self: Any, key: bytes) -> Any:
        return self._items[key][0] if self._live(key) else None

    def set(self, _self: Any, key: bytes, value: Any, ttl: float | None = None) -> bool:
        self._items[key] = (value, self._until(ttl))
        return True

    def add(self, _self: Any, key: bytes, value: Any, ttl: float | None = None) -> Any:
        if self._live(key):
            return False, b"exists"
        return self.set(_self, key, value, ttl)

    def incr(
        self,
        _self: Any,
        key: bytes,
        by: float,
        init: float | None = None,
        init_ttl: float | None = None,
    ) -> Any:
        if self._live(key):
            value, until = self._items[key]
        elif init is None:
            return None, b"not found"
        else:
            value, until = init, self._until(init_ttl)
        self._items[key] = (value + by, until)
        return value + by

    def delete(self, _self: Any, key: bytes) -> None:
        self._items.pop(key, None)

    def keys(self) -> list[bytes]:
        return [k for k in list(self._items) if self._live(k)]


class RedisHosts:
    def __init__(self) -> None:
        self._passwords: dict[tuple[str, int], str] = {}

    def add(self, host: str, port: int, password: str) -> None:
        self._passwords[host, port] = password

    def down(self, host: str, port: int) -> None:
        del self._passwords[host, port]

    def password(self, host: str, port: int) -> str | None:
        return self._passwords.get((host, port))


class _Null:
    pass


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


class LuaWorker:
    def __init__(
        self,
        *,
        package_path: str,
        shared: Mapping[str, SharedDict],
        clock: Clock,
        upstream: Upstream,
        redis_hosts: RedisHosts,
    ) -> None:
        self.logs: list[str] = []
        self._clock = clock
        self._upstream = upstream
        self._redis = redis_hosts
        self._timers: list[tuple[float, Any, tuple[Any, ...]]] = []
        self._null = _Null()
        self._lua = lua.LuaRuntime(encoding=None, unpack_returned_tuples=True, register_eval=False)
        g = self._lua.globals()
        self._is_array = self._lua.eval(b"function(t, mt) return getmetatable(t) == mt end")
        self._lua_function = self._lua.eval(
            b"function(f) return function(...) return f(...) end end"
        )
        self._array_mt = self._table({})
        g[b"package"][b"path"] = package_path.encode()
        self._ngx = self._make_ngx(shared)
        g[b"ngx"] = self._ngx
        loaded = g[b"package"][b"loaded"]
        for name, module in (
            ("cjson.safe", self._cjson()),
            ("bit", self._bit()),
            ("ngx.base64", self._table({"decode_base64url": self._b64url})),
            ("ffi", self._ffi()),
            ("resty.redis", self._table({"new": self._redis_client})),
        ):
            loaded[name.encode()] = module

    def require(self, name: str) -> Any:
        return self._lua.globals()[b"require"](name.encode())

    def table(self, value: Any) -> Any:
        return self._to_lua(value)

    def run(self, code: str) -> None:
        self._lua.execute(code.encode())

    def run_due_timers(self) -> None:
        while due := [t for t in self._timers if t[0] <= self._clock.now()]:
            timer = min(due, key=lambda t: t[0])
            self._timers.remove(timer)
            timer[1](False, *timer[2])

    def begin(self, variables: MutableMapping[str, str], method: str, body: bytes) -> None:
        def read(_t: Any, key: bytes) -> bytes | None:
            value = variables.get(key.decode())
            return None if value is None else value.encode("latin-1")

        def write(_t: Any, key: bytes, value: Any) -> None:
            variables[key.decode()] = _text(value)

        var = self._table({})
        meta = self._table(
            {"__index": self._lua_function(read), "__newindex": self._lua_function(write)}
        )
        self._ngx[b"var"] = self._lua.globals()[b"setmetatable"](var, meta)
        self._ngx[b"ctx"] = self._table({})
        self._ngx[b"req"] = self._table(
            {
                "get_method": lambda: method.encode(),
                "read_body": lambda: None,
                "get_body_data": lambda: body or None,
            }
        )

    def phase(self, code: str) -> tuple[int, dict[str, str], bytes] | None:
        self._said: list[bytes] = []
        self._exited: int | None = None
        self._ngx[b"header"] = self._table({})
        self._ngx[b"status"] = 0
        self.run(code)
        if self._exited is None:
            return None
        headers = {k.decode().lower(): _text(v) for k, v in self._ngx[b"header"].items()}
        return int(self._ngx[b"status"]) or self._exited, headers, b"".join(self._said)

    def value(self, code: str) -> str:
        return _text(self._lua.execute(code.encode()))

    def log_phase(self, code: str, status: int, headers: Mapping[str, str]) -> None:
        self._ngx[b"header"] = self._table(
            {k.replace("-", "_"): v.encode() for k, v in headers.items()}
        )
        self._ngx[b"status"] = status
        self.run(code)

    def _make_ngx(self, shared: Mapping[str, SharedDict]) -> Any:
        def exit_(status: float) -> None:
            self._exited = int(status)

        def at(delay: float, fn: Any, *args: Any) -> bool:
            self._timers.append((self._clock.now() + delay, fn, args))
            return True

        def log(_level: Any, *parts: Any) -> None:
            self.logs.append("".join(_text(p) for p in parts))

        return self._table(
            {
                "ERR": 4,
                "WARN": 5,
                "NOTICE": 6,
                "shared": self._table({k: self._shared(v) for k, v in shared.items()}),
                "now": self._clock.now,
                "time": lambda: int(self._clock.now()),
                "http_time": lambda t: formatdate(t, usegmt=True).encode(),
                "log": log,
                "say": lambda text: self._said.append(text + b"\n"),
                "print": lambda text: self._said.append(text),
                "exit": exit_,
                "timer": self._table({"at": at}),
                "worker": self._table({"id": lambda: 0}),
                "socket": self._table({"tcp": self._socket}),
            }
        )

    def _shared(self, d: SharedDict) -> Any:
        return self._table(
            {
                "get": d.get,
                "set": d.set,
                "add": d.add,
                "incr": d.incr,
                "delete": d.delete,
                "get_keys": lambda _self, _max: self._to_lua(d.keys()),
                "free_space": lambda _self: 4096,
            }
        )

    def _socket(self) -> Any:
        unread = b""

        def connect(_self: Any, addr: bytes, port: float) -> Any:
            try:
                self._upstream(b"")
            except OSError as exc:
                return None, str(exc).encode()
            return True

        def send(_self: Any, data: bytes) -> int:
            nonlocal unread
            unread = self._upstream(data)
            return len(data)

        def receive(_self: Any, what: Any) -> Any:
            nonlocal unread
            if what == b"*a":
                got, unread = unread, b""
                return got
            if what == b"*l":
                line, end, rest = unread.partition(b"\n")
                if not end:
                    return None, b"closed"
                unread = rest
                return line.rstrip(b"\r")
            size = int(what)
            if len(unread) < size:
                return None, b"closed"
            got, unread = unread[:size], unread[size:]
            return got

        return self._table(
            {
                "settimeout": lambda _self, _ms: None,
                "connect": connect,
                "send": send,
                "receive": receive,
                "close": lambda _self: True,
            }
        )

    def _cjson(self) -> Any:
        def decode(text: bytes) -> Any:
            try:
                return self._to_lua(json.loads(text))
            except ValueError as exc:
                return None, str(exc).encode()

        def encode(value: Any) -> bytes:
            return json.dumps(
                self._from_lua(value), ensure_ascii=False, separators=(",", ":")
            ).encode()

        return self._table(
            {
                "decode": decode,
                "encode": encode,
                "null": self._null,
                "array_mt": self._array_mt,
            }
        )

    def _bit(self) -> Any:
        def of(op: Callable[[int, int], int]) -> Callable[[float, float], int]:
            return lambda a, b: op(int(a), int(b))

        return self._table(
            {
                "band": of(operator.and_),
                "bor": of(operator.or_),
                "bxor": of(operator.xor),
                "lshift": of(operator.lshift),
                "rshift": of(operator.rshift),
            }
        )

    @staticmethod
    def _b64url(text: bytes) -> bytes | None:
        try:
            padded = text.translate(bytes.maketrans(b"-_", b"+/")) + b"=" * (-len(text) % 4)
            return base64.b64decode(padded, validate=True)
        except binascii.Error:
            return None

    def _ffi(self) -> Any:
        def new_key(_type: Any, _e: Any, raw: bytes, _len: Any) -> Any:
            return Ed25519PublicKey.from_public_bytes(raw)

        def init(ctx: Any, _p: Any, _t: Any, _e: Any, key: Any) -> int:
            ctx[b"key"] = key
            return 1

        def verify(ctx: Any, sig: bytes, _n: Any, message: bytes, _m: Any) -> int:
            try:
                ctx[b"key"].verify(sig, message)
            except InvalidSignature:
                return 0
            return 1

        functions = self._table(
            {
                "EVP_PKEY_new_raw_public_key": new_key,
                "EVP_PKEY_free": lambda _key: None,
                "EVP_MD_CTX_new": lambda: self._table({}),
                "EVP_MD_CTX_free": lambda _ctx: None,
                "EVP_DigestVerifyInit": init,
                "EVP_DigestVerify": verify,
                "ERR_clear_error": lambda: None,
            }
        )
        return self._table(
            {"cdef": lambda _text: None, "C": functions, "gc": lambda value, _free: value}
        )

    def _redis_client(self, _module: Any) -> Any:
        where, password, authed, db = ("", 0), "", False, 0

        def connect(_self: Any, host: bytes, port: float) -> Any:
            nonlocal where, password
            where = (host.decode(), int(port))
            wanted = self._redis.password(*where)
            if wanted is None:
                return None, b"connection refused"
            password = wanted
            return True

        def auth(_self: Any, given: bytes) -> Any:
            nonlocal authed
            authed = given.decode() == password
            return True if authed else (None, b"WRONGPASS")

        def select(_self: Any, number: float) -> bool:
            nonlocal db
            db = int(number)
            return True

        def eval_(_self: Any, script: bytes, nkeys: float, *args: Any) -> Any:
            if not authed:
                return None, b"NOAUTH Authentication required."
            client = redis.Redis(*where, db=db)
            values = [a if isinstance(a, bytes) else _text(a) for a in args if a is not None]
            try:
                return self._to_lua(client.eval(script.decode(), int(nkeys), *values))
            except redis.RedisError as exc:
                return False, str(exc).encode()

        return self._table(
            {
                "set_timeouts": lambda _self, *_ms: None,
                "connect": connect,
                "get_reused_times": lambda _self: 0,
                "auth": auth,
                "select": select,
                "eval": eval_,
                "close": lambda _self: True,
                "set_keepalive": lambda _self, *_a: True,
            }
        )

    def _table(self, values: Mapping[str, Any]) -> Any:
        return self._lua.table_from({k.encode(): v for k, v in values.items()})

    def _to_lua(self, value: Any) -> Any:
        if value is None:
            return self._null
        if isinstance(value, str):
            return value.encode()
        if isinstance(value, Mapping):
            return self._table({str(k): self._to_lua(v) for k, v in value.items()})
        if isinstance(value, list | tuple):
            return self._lua.table_from([self._to_lua(v) for v in value])
        return value

    def _from_lua(self, value: Any) -> Any:
        if value is self._null:
            return None
        if isinstance(value, bytes):
            return value.decode()
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if lua.lua_type(value) != "table":
            return value
        items = dict(value.items())
        if self._is_array(value, self._array_mt) or (
            items and set(items) == set(range(1, len(items) + 1))
        ):
            return [self._from_lua(items[i]) for i in range(1, len(items) + 1)]
        return {_text(k): self._from_lua(v) for k, v in items.items()}
