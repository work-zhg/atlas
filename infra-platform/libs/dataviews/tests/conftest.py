from __future__ import annotations

import pytest
from atlas_dataviews import Asker, GrantedPermit, LocalGate, ViewCatalog, ViewQueries
from view_lake import NORTH, PLATFORM, Lake


@pytest.fixture(scope="session")
def shared_lake() -> Lake:
    return Lake(days=3)


@pytest.fixture
def lake(shared_lake: Lake) -> Lake:
    shared_lake.sent.clear()
    shared_lake.fails = None
    return shared_lake


@pytest.fixture
def queries(lake: Lake) -> ViewQueries:
    gate = LocalGate(total=lambda: 4, each=lambda: 2, wait_s=lambda: 0.05)
    return ViewQueries(lake, ViewCatalog(lake), gate)


@pytest.fixture
def north() -> Asker:
    return Asker(NORTH, "lin", platform=False)


@pytest.fixture
def operator() -> Asker:
    return Asker(PLATFORM, "chen", platform=True)


@pytest.fixture
def granted() -> GrantedPermit:
    return GrantedPermit()
