from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.api import Api
from conftest import ADMIN, API, Lab

GONE = (404, "CONNECTION_NOT_FOUND")
OTHER = "乙管理员"


def empty(said: dict[str, Any]) -> bool:
    return said["ok"] is False and "rows" not in said and "result" not in said


@pytest.mark.case("ISO-A03")
def test_iso_a03(lab: Lab, companies: Any, api_as: Callable[..., Api]) -> None:
    data = lab.dataset(ADMIN, "表更新")
    board = lab.board(ADMIN, "只给自己企业", [lab.chart(data, "明细")])
    conn, dataset, made = lab.source(ADMIN), data["dataset_uuid"], board["dashboard_uuid"]
    other = companies["yi"]
    api = api_as(other, next(iter(other.people)))
    no_board, no_data = (404, "DASHBOARD_NOT_FOUND"), (404, "DATASET_NOT_FOUND")
    try:
        assert api.refusal("GET", f"{API}/dashboards/{made}") == no_board
        assert api.refusal("POST", f"{API}/dashboards/{made}/export", {}) == no_board
        assert api.refusal("GET", f"{API}/datasets/{dataset}") == no_data
        assert empty(api.post(f"{API}/query", {"query": lab.chart(data, "明细")["query"]}))
        assert empty(api.get(f"{API}/datasets/{dataset}/rows"))
        assert api.refusal("GET", f"{API}/connections/{conn}") == GONE
        assert api.refusal("POST", f"{API}/connections/{conn}/test") == GONE
    finally:
        lab.api(ADMIN).delete(f"{API}/dashboards/{made}")
        lab.api(ADMIN).delete(f"{API}/datasets/{dataset}")
