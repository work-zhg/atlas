from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any


def skill_files(
    name: str = "demo",
    description: str = "演示技能：用于测试发布流程。不用于真实任务。",
    *,
    extra: dict[str, bytes] | None = None,
    body: str = "# Demo\n\n按步骤做事。\n",
) -> dict[str, bytes]:
    files = {
        "SKILL.md": f"---\nname: {name}\ndescription: {description}\n---\n\n{body}".encode(),
    }
    files.update(extra or {})
    return files


def make_zip(files: dict[str, bytes], *, root: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for path, data in files.items():
            archive.writestr(f"{root}/{path}" if root else path, data)
    return buf.getvalue()


def write_dir(tmp: Path, files: dict[str, bytes]) -> Path:
    for path, data in files.items():
        target = tmp / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return tmp


TEST_TENANT = "00000000-0000-0000-0000-00000000000a"
OTHER_TENANT = "00000000-0000-0000-0000-00000000000b"
OPS_KEY = "test-ops-key"


def ops_signed(request: Any) -> Any:
    from uuid import uuid4

    from atlas_opsapi import OperatorStamp, sign

    raw = request.read()
    path = request.url.raw_path.decode()
    stamp = OperatorStamp(operator_name="值班", idempotency_key=uuid4())
    request.headers.update(sign(OPS_KEY.encode(), request.method, path, raw, stamp=stamp))
    return request
