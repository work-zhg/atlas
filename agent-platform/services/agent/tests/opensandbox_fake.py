from __future__ import annotations

import asyncio
import contextlib
import email.parser
import email.policy
import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import urllib.parse
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import httpx
from pydantic import SecretStr

if TYPE_CHECKING:
    from atlas_agent.settings import Settings

LIFECYCLE_URL = "http://osb"
EXECD_PORT = 44772
BRIDGE_PORT = 8900
EGRESS_PORT = 18080
HOME = "/home/agent"
_CURSOR = "EXECD-COMMANDS-TAIL-CURSOR"


@dataclass
class _Command:
    proc: subprocess.Popen[bytes]
    log: Path


@dataclass
class FakeSandbox:
    id: str
    spec: dict[str, Any]
    state: str
    created_at: datetime
    workspace: Path
    mount: str = "/workspace"
    bridges: dict[int, str] = field(default_factory=dict)
    bridge_cmds: dict[str, str] = field(default_factory=dict)
    pending_gets: int = 0
    commands: dict[str, _Command] = field(default_factory=dict)
    bridge_unready: int = 0
    vault: dict[str, Any] | None = None
    vault_posts: list[dict[str, Any]] = field(default_factory=list)
    vault_patches: list[dict[str, Any]] = field(default_factory=list)
    policy: dict[str, Any] | None = None

    @property
    def metadata(self) -> dict[str, str]:
        return dict(self.spec.get("metadata") or {})

    @property
    def token(self) -> str:
        return str((self.spec.get("env") or {}).get("EXECD_ACCESS_TOKEN", ""))

    def view(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": {"state": self.state},
            "metadata": self.metadata,
            "createdAt": self.created_at.isoformat().replace("+00:00", "Z"),
        }


class FakeOpenSandbox:
    def __init__(self, root: Path, *, host: str = "osb") -> None:
        self.root = root
        self.host = host
        self.sandboxes: dict[str, FakeSandbox] = {}
        self.created: list[FakeSandbox] = []
        self.deleted: list[str] = []
        self.lifecycle_calls: list[str] = []
        self.create_state = "Running"
        self.pending_gets = 0
        self.create_delay_s = 0.0
        self.submit_delay_s = 0.0
        self.cpu_pct: float | None = 50.0
        self.bridge_unready = 0
        self.bridge_fails = False
        self.drop_init = False
        self.reject_commands = False
        self.page_size = 100
        self._broken = 0
        self.prefix = f"sbx{uuid4().hex[:6]}"
        self._ids = itertools.count(1)
        self.async_transport = httpx.MockTransport(self._handle_async)
        self.sync_transport = httpx.MockTransport(self._handle)

    def add(
        self, spec: dict[str, Any], *, state: str = "Running", age_s: float = 0.0
    ) -> FakeSandbox:
        volumes = spec.get("volumes") or []
        volume = volumes[0] if volumes else {}
        ws = volume.get("subPath") or (spec.get("metadata") or {}).get("atlas.thread", "none")
        sb = FakeSandbox(
            id=f"{self.prefix}-{next(self._ids)}",
            spec=spec,
            state=state,
            created_at=datetime.fromtimestamp(datetime.now(UTC).timestamp() - age_s, UTC),
            workspace=self.workspace(ws),
            mount=volume.get("mountPath") or "/workspace",
            pending_gets=self.pending_gets if state == "Pending" else 0,
            bridge_unready=self.bridge_unready,
        )
        self.sandboxes[sb.id] = sb
        return sb

    def workspace(self, ws: str) -> Path:
        path = self.root / ws
        path.mkdir(parents=True, exist_ok=True)
        return path

    def break_execd(self, n: int) -> None:
        self._broken = n

    def restart_execd(self, sandbox_id: str) -> None:
        sb = self.sandboxes[sandbox_id]
        for cmd in sb.commands.values():
            _kill(cmd.proc)
        sb.commands.clear()

    def vanish(self, sandbox_id: str) -> None:
        sb = self.sandboxes.pop(sandbox_id)
        for cmd in sb.commands.values():
            _kill(cmd.proc)

    def running(self) -> list[FakeSandbox]:
        return [sb for sb in self.sandboxes.values() if sb.state == "Running"]

    def close(self) -> None:
        for sb in self.sandboxes.values():
            for cmd in sb.commands.values():
                _kill(cmd.proc)

    async def _handle_async(self, request: httpx.Request) -> httpx.Response:
        if self.create_delay_s and request.method == "POST" and request.url.host == self.host:
            await asyncio.sleep(self.create_delay_s)
        response = self._handle(request)
        if self.submit_delay_s and request.method == "POST" and request.url.path == "/command":
            await asyncio.sleep(self.submit_delay_s)
        return response

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == self.host:
            return self._lifecycle(request)
        if request.url.host.endswith(".execd"):
            return self._execd(request)
        raise httpx.ConnectError(f"unknown host {request.url.host}", request=request)

    def _lifecycle(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        self.lifecycle_calls.append(f"{method} {path}")
        if path == "/v1/sandboxes" and method == "POST":
            spec = json.loads(request.content)
            sb = self.add(spec, state=self.create_state)
            self.created.append(sb)
            return httpx.Response(202, json=sb.view())
        if path == "/v1/sandboxes" and method == "GET":
            return self._list(request)
        parts = path.removeprefix("/v1/sandboxes/").split("/")
        sb = self.sandboxes.get(parts[0])
        if sb is None:
            return httpx.Response(404, json={"message": f"sandbox {parts[0]} not found"})
        if len(parts) == 1 and method == "GET":
            if sb.state == "Pending":
                sb.pending_gets -= 1
                if sb.pending_gets <= 0:
                    sb.state = "Running"
            return httpx.Response(200, json=sb.view())
        if len(parts) == 1 and method == "DELETE":
            self.vanish(sb.id)
            self.deleted.append(sb.id)
            return httpx.Response(204)
        if len(parts) == 3 and parts[1] == "endpoints":
            body: dict[str, Any] = {"endpoint": f"{sb.id}.execd:{parts[2]}"}
            if int(parts[2]) == EGRESS_PORT:
                body["headers"] = {"OPENSANDBOX-EGRESS-AUTH": f"egress-{sb.id}"}
            return httpx.Response(200, json=body)
        return httpx.Response(405)

    def _list(self, request: httpx.Request) -> httpx.Response:
        raw = urllib.parse.unquote(request.url.params.get("metadata", ""))
        want = dict(urllib.parse.parse_qsl(raw))
        page = int(request.url.params.get("page", "1"))
        match = [
            sb.view()
            for sb in self.sandboxes.values()
            if all(sb.metadata.get(k) == v for k, v in want.items())
        ]
        start = (page - 1) * self.page_size
        body = {
            "items": match[start : start + self.page_size],
            "pagination": {"page": page, "hasNextPage": start + self.page_size < len(match)},
        }
        return httpx.Response(200, json=body)

    def _execd(self, request: httpx.Request) -> httpx.Response:
        if self._broken > 0:
            self._broken -= 1
            raise httpx.ConnectError("connection refused", request=request)
        sb = self.sandboxes.get(request.url.host.removesuffix(".execd"))
        if sb is None or sb.state not in ("Running", "Allocated"):
            raise httpx.ConnectError("no route to host", request=request)
        if request.url.port == EGRESS_PORT:
            return self._egress(sb, request)
        if request.url.port != EXECD_PORT:
            return self._bridge(sb, request)
        if request.headers.get("X-EXECD-ACCESS-TOKEN") != sb.token:
            return httpx.Response(401, json={"message": "bad token"})
        path, method, params = request.url.path, request.method, request.url.params
        if path == "/command" and method == "POST":
            return self._start(sb, json.loads(request.content))
        if path == "/command" and method == "DELETE":
            cmd = sb.commands.get(params.get("id", ""))
            if cmd:
                _kill(cmd.proc)
            return httpx.Response(200 if cmd else 404)
        if path.startswith("/command/status/"):
            cmd = sb.commands.get(path.rsplit("/", 1)[-1])
            if cmd is None:
                return httpx.Response(404, json={"message": "command not found"})
            code = cmd.proc.poll()
            return httpx.Response(
                200, json={"running": code is None, "exit_code": code, "error": ""}
            )
        if path.startswith("/command/") and path.endswith("/logs"):
            cmd = sb.commands.get(path.split("/")[2])
            if cmd is None:
                return httpx.Response(400, json={"message": "invalid command id"})
            data = cmd.log.read_bytes()
            cursor = int(params.get("cursor", "0"))
            return httpx.Response(200, content=data[cursor:], headers={_CURSOR: str(len(data))})
        if path == "/metrics":
            if self.cpu_pct is None:
                return httpx.Response(500)
            return httpx.Response(200, json={"cpu_used_pct": self.cpu_pct})
        if path.startswith("/files"):
            return self._files(sb, request)
        if path == "/directories" and method == "POST":
            for pod_path, perm in json.loads(request.content).items():
                local = self._local(sb, pod_path)
                existed = local.exists()
                local.mkdir(parents=True, exist_ok=True)
                if not existed and perm.get("mode"):
                    local.chmod(int(str(perm["mode"]), 8))
            return httpx.Response(200)
        if path == "/directories" and method == "DELETE":
            for pod_path in params.get_list("path"):
                shutil.rmtree(self._local(sb, pod_path), ignore_errors=True)
            return httpx.Response(200)
        return httpx.Response(404)

    def home(self, sandbox_id: str) -> Path:
        return self.root / f"home-{sandbox_id}"

    def tmp(self, sandbox_id: str) -> Path:
        return self.root / f"tmp-{sandbox_id}"

    def env_file(self, sandbox_id: str) -> dict[str, str]:
        path = self.tmp(sandbox_id) / ".execd" / "env"
        if not path.is_file():
            return {}
        out: dict[str, str] = {}
        for m in re.finditer(
            r"^([A-Za-z_][A-Za-z0-9_]*)=('([^']*)'|\"((?:[^\"\\]|\\.)*)\")$",
            path.read_text(),
            re.M | re.S,
        ):
            single, double = m.group(3), m.group(4)
            if single is not None:
                out[m.group(1)] = single
            else:
                out[m.group(1)] = (
                    double.replace("\\n", "\n").replace('\\"', '"').replace("\\\\", "\\")
                )
        return out

    @staticmethod
    def _bridge(sb: FakeSandbox, request: httpx.Request) -> httpx.Response:
        session = sb.bridges.get(int(request.url.port or 0))
        if session is None:
            raise httpx.ConnectError("connection refused", request=request)
        if request.url.path != "/readyz":
            return httpx.Response(404)
        headers = {"X-Session-Id": session}
        if sb.bridge_unready > 0:
            sb.bridge_unready -= 1
            return httpx.Response(503, headers=headers)
        return httpx.Response(200, headers=headers)

    @staticmethod
    def _egress(sb: FakeSandbox, request: httpx.Request) -> httpx.Response:
        if "credentialProxy" not in sb.spec:
            if "networkPolicy" not in sb.spec:
                raise httpx.ConnectError("没有 egress sidecar", request=request)
            if request.url.path == "/credential-vault":
                return httpx.Response(412, text="credential vault requires transparent mitmproxy")
        if request.headers.get("OPENSANDBOX-EGRESS-AUTH") != f"egress-{sb.id}":
            return httpx.Response(401)
        if request.url.path == "/policy" and request.method == "PUT":
            sb.policy = json.loads(request.content)
            return httpx.Response(200, json=sb.policy)
        if request.url.path != "/credential-vault":
            return httpx.Response(404)
        if request.method == "GET":
            if sb.vault is None:
                return httpx.Response(404)
            creds = [{"name": c["name"]} for c in sb.vault["credentials"]]
            return httpx.Response(
                200,
                json={
                    "revision": sb.vault["revision"],
                    "credentials": creds,
                    "bindings": sb.vault["bindings"],
                },
            )
        if request.method == "POST":
            if sb.vault is not None:
                return httpx.Response(409)
            body = json.loads(request.content)
            sb.vault_posts.append(body)
            sb.vault = body | {"revision": 1}
            return httpx.Response(201, json={"revision": 1})
        if request.method == "PATCH":
            if sb.vault is None:
                return httpx.Response(404)
            body = json.loads(request.content)
            if body.get("expectedRevision") not in (None, sb.vault["revision"]):
                return httpx.Response(409)
            sb.vault_patches.append(body)
            for key in ("credentials", "bindings"):
                change = body.get(key) or {}
                items = {i["name"]: i for i in sb.vault[key]}
                for name in change.get("delete", []):
                    items.pop(name, None)
                for item in [*change.get("replace", []), *change.get("add", [])]:
                    items[item["name"]] = item
                sb.vault[key] = list(items.values())
            sb.vault["revision"] += 1
            return httpx.Response(200, json={"revision": sb.vault["revision"]})
        if request.method == "DELETE":
            if sb.vault is None:
                return httpx.Response(404)
            sb.vault = None
            return httpx.Response(204)
        return httpx.Response(405)

    def _start(self, sb: FakeSandbox, body: dict[str, Any]) -> httpx.Response:
        assert body.get("background") is True, "命令必须后台提交（前台命令断线即被杀）"
        if self.reject_commands:
            return httpx.Response(400, json={"message": "rejected"})
        cmd_id = f"cmd-{next(self._ids)}"
        log = self.root / f"{cmd_id}.log"
        envs: dict[str, str] = body.get("envs") or {}
        command = body["command"]
        if "ATLAS_BRIDGE_SESSION_ID" in envs:
            session = envs["ATLAS_BRIDGE_SESSION_ID"]
            if self.bridge_fails:
                command = "echo 'bridge 起不来' >&2; exit 1"
            else:
                sb.bridges[int(envs["ATLAS_BRIDGE_LISTEN_PORT"])] = session
                sb.bridge_cmds[session] = cmd_id
                command = "sleep 600"
            envs = {}
        elif (stop := re.search(r"atlas-bridge/([^/.\s]+)\.pid", command)) and "kill" in command:
            session = stop.group(1)
            sb.bridges = {p: s for p, s in sb.bridges.items() if s != session}
            if (old := sb.commands.get(sb.bridge_cmds.pop(session, ""))) is not None:
                _kill(old.proc)
            command = "true"
        with log.open("wb") as out:
            proc = subprocess.Popen(
                ["bash", "-c", command],
                cwd=self._local(sb, body.get("cwd") or sb.mount),
                env={**os.environ, **self.env_file(sb.id), **envs},
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        sb.commands[cmd_id] = _Command(proc, log)
        if self.drop_init:
            return httpx.Response(200, content=b"")
        events = [{"type": "init", "text": cmd_id}, {"type": "ping"}]
        return httpx.Response(200, content="".join(json.dumps(e) + "\n\n" for e in events).encode())

    def _files(self, sb: FakeSandbox, request: httpx.Request) -> httpx.Response:
        path, method, params = request.url.path, request.method, request.url.params
        if path == "/files/info":
            pod_path = params["path"]
            local = self._local(sb, pod_path)
            if not local.exists():
                return httpx.Response(404)
            kind = "file" if local.is_file() else "directory"
            size = local.stat().st_size if kind == "file" else 0
            return httpx.Response(
                200, json={pod_path: {"path": pod_path, "size": size, "type": kind}}
            )
        if path == "/files/download":
            local = self._local(sb, params["path"])
            if not local.is_file():
                return httpx.Response(404)
            return httpx.Response(200, content=local.read_bytes())
        if path == "/files/upload":
            meta, data = _multipart(request)
            local = self._local(sb, meta["path"])
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(data)
            if meta.get("mode"):
                local.chmod(int(str(meta["mode"]), 8))
            return httpx.Response(200)
        if path == "/files/mv" and method == "POST":
            for item in json.loads(request.content):
                src, dest = self._local(sb, item["src"]), self._local(sb, item["dest"])
                if not src.exists():
                    return httpx.Response(404, json={"message": "source path not found"})
                if dest.exists():
                    return httpx.Response(500, json={"message": "destination path already exists"})
                dest.parent.mkdir(parents=True, exist_ok=True)
                src.rename(dest)
            return httpx.Response(200)
        if path == "/files/search":
            base = self._local(sb, params["path"])
            if not base.is_dir():
                return httpx.Response(404)
            found = [
                {"path": self._pod(sb, p), "size": p.stat().st_size, "type": "file"}
                for p in sorted(base.rglob("*"))
                if p.is_file()
            ]
            return httpx.Response(200, json=found)
        if path == "/files" and method == "DELETE":
            for pod_path in params.get_list("path"):
                self._local(sb, pod_path).unlink(missing_ok=True)
            return httpx.Response(200)
        return httpx.Response(404)

    def _local(self, sb: FakeSandbox, pod_path: str) -> Path:
        if pod_path == "/tmp":
            return sb.workspace
        if pod_path.startswith("/tmp/"):
            return self.tmp(sb.id) / pod_path.removeprefix("/tmp/")
        if pod_path == HOME or pod_path.startswith(f"{HOME}/"):
            return self.home(sb.id) / pod_path.removeprefix(HOME).lstrip("/")
        assert pod_path == sb.mount or pod_path.startswith(f"{sb.mount}/"), pod_path
        return sb.workspace / pod_path.removeprefix(sb.mount).lstrip("/")

    @staticmethod
    def _pod(sb: FakeSandbox, local: Path) -> str:
        return f"{sb.mount}/" + local.relative_to(sb.workspace).as_posix()


def _multipart(request: httpx.Request) -> tuple[dict[str, Any], bytes]:
    head = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    msg = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(head + request.content)
    parts = {
        part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
        for part in msg.iter_parts()
    }
    return json.loads(parts["metadata"]), parts["file"]


def _kill(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def fake_settings(**overrides: Any) -> Settings:
    from atlas_agent.settings import get_settings

    base: dict[str, Any] = {
        "sandbox_enabled": True,
        "opensandbox_sbx_url": LIFECYCLE_URL,
        "opensandbox_sbx_api_key": SecretStr("test-key"),
        "opensandbox_cli_url": LIFECYCLE_URL,
        "opensandbox_cli_api_key": SecretStr("test-key"),
        "opensandbox_timeout_s": 5.0,
        "sandbox_binding_cache_s": 0.0,
    }
    return get_settings().model_copy(update=base | overrides)
