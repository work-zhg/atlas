from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager

from atlas_itest.api import Api
from atlas_itest.cluster import Cluster
from conftest import Lab

SYSTEMS = "/opscenter/api/systems"
TOPICS = ("考勤", "休假", "报销", "采购", "差旅", "培训", "招聘", "合同", "资产", "保密")
COPY = """
INSERT INTO {table} OVERRIDING SYSTEM VALUE
SELECT (jsonb_populate_record(t, {changes} || jsonb_build_object(
  'id', nextval(pg_get_serial_sequence('{table}', 'id'))))).*
FROM {table} t {more};
"""


@contextmanager
def roomy(ops: Api, lab: Lab) -> Iterator[None]:
    path = f"{SYSTEMS}/modelgateway/proxy/market/tenants/{lab.company.id}/adoptions"
    (given,) = [m["adoption"] for m in ops.get(path) if m["name"] == lab.config.chat_model]
    before = given["limit"] if given["limit_overridden"] else {"rpm": None, "concurrency": None}
    ops.patch(f"{path}/{given['id']}", {"rpm": 600, "concurrency": 60})
    try:
        yield
    finally:
        ops.patch(f"{path}/{given['id']}", before)


@contextmanager
def quota(ops: Api, lab: Lab, running: int) -> Iterator[None]:
    path = f"{SYSTEMS}/atlas/proxy/quotas/{lab.company.id}"
    body = {"running_runs": running, "sandboxes": 8, "storage_bytes": None}
    ops.put(path, body | {"use_default": False})
    try:
        yield
    finally:
        ops.put(path, {"use_default": True})


def copied(table: str, changes: dict[str, str], more: str) -> str:
    pairs = ", ".join(f"'{k}', {v}" for k, v in changes.items())
    return COPY.format(table=table, changes=f"jsonb_build_object({pairs})", more=more)


def fill(cluster: Cluster, thread: str, count: int, turns: int = 0, events: int = 0) -> None:
    topics = f"'{json.dumps(TOPICS, ensure_ascii=False)}'::jsonb"
    word = f"({topics} ->> (n.k %% 10))".replace("%%", "%")
    said = "jsonb_build_array(jsonb_build_object('type', 'text', 'text', {}))"
    steps = [
        "BEGIN;",
        f"CREATE TEMP TABLE one ON COMMIT DROP AS SELECT k, gen_random_uuid() AS made"
        f" FROM generate_series(1, {count}) k;",
        copied(
            "thread",
            {
                "thread_uuid": "n.made",
                "title": f"{word} || '的事情要怎么办，第 ' || n.k || ' 次问'",
                "title_source": "'manual'",
                "created_at": "now() - n.k * interval '8 hours'",
                "updated_at": "now() - n.k * interval '8 hours'",
            },
            f"JOIN one n ON true WHERE t.thread_uuid = '{thread}'",
        ),
        copied(
            "message",
            {
                "message_uuid": "gen_random_uuid()",
                "thread_uuid": "n.made",
                "content": said.format(f"'关于' || {word} || '：' || repeat('照规定办。', 40)"),
                "created_at": "now() - n.k * interval '8 hours'",
            },
            f"JOIN one n ON true WHERE t.thread_uuid = '{thread}'",
        ),
    ]
    if turns:
        steps += [
            f"CREATE TEMP TABLE turn ON COMMIT DROP AS SELECT k, gen_random_uuid() AS made"
            f" FROM generate_series(1, {turns}) k;",
            f"CREATE TEMP TABLE kept ON COMMIT DROP AS SELECT max(thread_seq) AS s"
            f" FROM run_event WHERE thread_uuid = '{thread}';",
            copied(
                "run",
                {
                    "run_uuid": "n.made",
                    "root_run_uuid": "n.made",
                    "last_seq": f"{events // turns}",
                    "created_at": "t.created_at - (300 - n.k) * interval '1 minute'",
                },
                f"JOIN turn n ON true WHERE t.thread_uuid = '{thread}'",
            ),
            copied(
                "message",
                {
                    "message_uuid": "gen_random_uuid()",
                    "run_uuid": "n.made",
                    "content": said.format("'第 ' || n.k || ' 轮：' || repeat('照规定办。', 60)"),
                    "created_at": "t.created_at - (300 - n.k) * interval '1 minute'",
                },
                f"JOIN turn n ON true WHERE t.thread_uuid = '{thread}'",
            ),
            copied(
                "run_event",
                {
                    "event_uuid": "gen_random_uuid()",
                    "run_uuid": "n.made",
                    "seq": "s.k",
                    "thread_seq": f"kept.s + (n.k - 1) * {events // turns} + s.k",
                    "ts": "t.ts - (300 - n.k) * interval '1 minute'",
                },
                f"JOIN turn n ON true JOIN generate_series(1, {events // turns}) s(k) ON true"
                f" JOIN kept ON true WHERE t.thread_uuid = '{thread}' AND t.type = 'message.delta'"
                " AND t.id = (SELECT min(id) FROM run_event WHERE type = 'message.delta'"
                f" AND thread_uuid = '{thread}')",
            ),
        ]
    cluster.psql("atlas", "\n".join([*steps, "COMMIT;"]))


def first_words(lab: Lab, run: str) -> float:
    (row,) = lab.rows(
        "SELECT extract(epoch FROM (SELECT min(ts) FROM run_event e WHERE e.run_uuid = r.run_uuid"
        " AND type IN ('thinking.delta', 'message.delta')) - r.created_at) AS s"
        " FROM run r WHERE run_uuid = %(r)s",
        r=run,
    )
    return float(row["s"])
