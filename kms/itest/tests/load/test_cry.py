from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from atlas_itest.cluster import Cluster
from atlas_itest.load import Server
from conftest import APP, SERVICE, TestKey

PRESS = Path(__file__).with_name("press.py")
TIERS = ((20, 1), (50, 1), (20, 100))
LIMIT_MS = 200


@pytest.mark.case("CRY-L01")
def test_cry_l01(
    key: TestKey, cluster: Cluster, server: Server, kept: Callable[[Any], None]
) -> None:
    where = urlsplit(SERVICE)
    url = SERVICE.replace(str(where.hostname), cluster.address("atlas-kms"))
    given = {"url": url, "key": key.code, "app": APP, "seconds": 120}
    done, others = [], "caller_code <> %(a)s AND outcome <> 'ok' AND created_at >= %(t)s"
    try:
        for workers, batch in TIERS:
            began = time.time()
            body = json.dumps({**given, "workers": workers, "batch": batch})
            shell = cluster.pressing(PRESS.read_text(), body)
            time.sleep(60)
            key.does("rotate")
            found = json.loads(shell())
            busy = {
                "KMS": server.peak("atlas-kms", began),
                "数据库": server.peak("postgres", began),
            }
            done.append({**found, **busy, **server.summary(began)})
            assert server.fine
    finally:
        rows = key.rows(
            "SELECT action, outcome, count(*) AS n FROM kms_audit_event WHERE key_uuid = %(k)s"
            " AND created_at >= %(t)s AND caller_code = %(a)s GROUP BY 1, 2",
            a=APP,
        )
        refused = key.rows(f"SELECT caller_code FROM kms_audit_event WHERE {others}", a=APP)
        kept({"每一档": done, "审计": rows, "别的应用被拒绝": len(refused)})
    assert [d["没成"] for d in done] == [{}] * len(TIERS)
    asked = {
        "decrypt": sum(d["解密条数"] for d in done),
        "encrypt": sum(d["加密条数"] for d in done),
    }
    assert {r["action"]: r["n"] for r in rows if r["outcome"] == "ok"} == asked
    assert refused == []
    assert done[1]["95% ms"] <= LIMIT_MS
