"""几组路由共用的：分页参数、前缀、谁操作的。"""

from __future__ import annotations

from typing import Annotated

from atlas_opsapi import OperatorStamp
from fastapi import Depends, Query, Request

__all__ = ["PREFIX", "Limit", "Offset", "Operator", "Search", "verified"]

#: 都挂在 /ops/v1 下面；运营中心按这个前缀放行（opscenter 的 gateway.py）
PREFIX = "/monitoring"

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
Search = Annotated[str, Query(max_length=60)]


async def _operator(request: Request) -> str:
    """验签名，拿到运营中心带来的「谁操作的」。guard 由 app.py 放在 app.state。"""
    stamp: OperatorStamp = await request.app.state.ops_guard.verify(request)
    # 能进来的只有运营人员，名字前面不用再写「运营：」
    return stamp.operator_name or stamp.who


#: 谁操作的。★ 每组路由也整组挂着它：没有签名的一个接口都进不去，同一个请求里只验一次
Operator = Annotated[str, Depends(_operator)]
verified = Depends(_operator)
