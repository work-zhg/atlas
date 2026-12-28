from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path

SYSTEM = ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf", "-n", "atlas-system"]
INFRA = [*SYSTEM[:2], "-n", "atlas-infra"]
SECRET, FIELD, APP = "atlas-kms-root", "root_keys", "deployment/atlas-kms"
REPLICAS = 2


def run(command: list[str], text: str = "") -> str:
    return subprocess.run(command, input=text, stdout=-1, text=True, check=True).stdout


def lines() -> list[str]:
    data = json.loads(run([*SYSTEM, "get", "secret", SECRET, "-o", "json"]))["data"]
    return [n for n in base64.b64decode(data[FIELD]).decode().splitlines() if n.strip()]


def named(line: str) -> str:
    return line.partition("=")[0].strip()


def put(kept: list[str]) -> None:
    value = base64.b64encode("\n".join(kept).encode()).decode()
    patch = json.dumps({"data": {FIELD: value}})
    run([*SYSTEM, "patch", "secret", SECRET, "--type=merge", "--patch-file=/dev/stdin"], patch)
    run([*SYSTEM, "rollout", "restart", APP])
    run([*SYSTEM, "rollout", "status", APP, "--timeout=300s"])
    for _ in range(60):
        pods = run([*SYSTEM, "get", "pod", "-l", "app=atlas-kms", "-o", "name"]).split()
        if len(pods) == REPLICAS:
            return
        time.sleep(2)
    sys.exit("旧的副本两分钟还没退出")


def keep(folder: str) -> None:
    os.umask(0o077)
    place = Path(folder)
    place.mkdir(mode=0o700, parents=True)
    dump = ["exec", "postgres-0", "--", "pg_dump", "-U", "atlas", "-d", "atlas_kms", "-Fc"]
    with (place / "atlas_kms.dump").open("wb") as out:
        subprocess.run([*INFRA, *dump], stdout=out, check=True)
    secret = run([*SYSTEM, "get", "secret", SECRET, "-o", "yaml"])
    (place / f"{SECRET}.yaml").write_text(secret)
    for file in sorted(place.iterdir()):
        print(file, file.stat().st_size)


def add(root: str) -> None:
    kept = lines()
    if root in map(named, kept):
        sys.exit(f"已经有 {root}")
    made = run(
        [*SYSTEM, "exec", APP, "-c", "kms", "--", "python", "-m", "atlas_kms", "root", "new", root]
    )
    put([made.strip(), *kept])


def first(root: str) -> None:
    kept = lines()
    if named(kept[0]) != root:
        put(sorted(kept, key=lambda n: named(n) != root))


def drop(root: str) -> None:
    kept = lines()
    count = f"SELECT count(*) FROM kms_key_material WHERE root_id = '{named(root)}'"
    psql = ["exec", "postgres-0", "--", "psql", "-U", "atlas", "-d", "atlas_kms", "-Atc", count]
    used = int(run([*INFRA, *psql]))
    if used or named(kept[0]) == root:
        sys.exit(f"{root} 还不能去掉：包着 {used} 份")
    if root in map(named, kept):
        put([n for n in kept if named(n) != root])


if __name__ == "__main__":
    action, target = sys.argv[1:]
    {"keep": keep, "add": add, "first": first, "drop": drop}[action](target)
    print("现在的顺序：", [named(n) for n in lines()])
