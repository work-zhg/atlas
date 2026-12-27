from __future__ import annotations

import pytest
from atlas_itest.company import root_dept
from atlas_itest.kit import Kit, at_once
from conftest import UC


@pytest.mark.case("USR-A05")
def test_usr_a05(kit: Kit) -> None:
    dept = root_dept(kit.admin)["id"]
    for _ in range(5):
        account = kit.account()
        body = {
            "name": kit.named("同一个人"),
            "account": account,
            "email": f"{account}@example.com",
            "dept_id": dept,
        }
        got = at_once(lambda body=body: kit.admin.refusal("POST", f"{UC}/users", body))
        assert sorted(got) == [(201, ""), (409, "ACCOUNT_EXISTS")]
        (made,) = kit.rows("SELECT uuid FROM uc_user WHERE account = %(a)s", a=account)
        found = kit.rows("SELECT 1 FROM uc_user_credential WHERE user_uuid = %(u)s", u=made["uuid"])
        assert len(found) == 1
