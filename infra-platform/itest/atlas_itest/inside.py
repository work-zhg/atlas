from __future__ import annotations

import json
import shlex
import subprocess
from dataclasses import dataclass
from typing import Any

from .config import Config

POD = "export KUBECONFIG=/etc/kubernetes/admin.conf; kubectl -n atlas-itest exec -i fake-tools --"
SEND = """
import json, sys, urllib.error, urllib.request
call = json.load(sys.stdin)
head = {"content-type": "application/json", **call["headers"]}
data = json.dumps(call["body"]).encode()
request = urllib.request.Request(call["url"], data=data, headers=head)
try:
    got = urllib.request.urlopen(request, timeout=20)
except urllib.error.HTTPError as error:
    got = error
answer = {"status": got.status, "request_id": got.headers.get("x-request-id", "")}
print(json.dumps({**answer, "body": json.loads(got.read() or "null")}))
"""


@dataclass(frozen=True)
class Answer:
    status: int
    body: Any
    request_id: str

    @property
    def code(self) -> str:
        return str(self.body.get("code", "")) if self.status >= 400 else ""

    @property
    def message(self) -> str:
        return str(self.body.get("message", ""))


def post_inside(config: Config, url: str, body: Any, headers: dict[str, str]) -> Answer:
    call = json.dumps({"url": url, "body": body, "headers": headers})
    done = subprocess.run(
        [config.server_shell, f"{POD} python3 -I -c {shlex.quote(SEND)}"],
        input=call,
        capture_output=True,
        text=True,
        check=True,
    )
    return Answer(**json.loads(done.stdout))
