"""最底下的一层（c4-model/infra-platform/servicekit/code-servicekit.html）。

每个服务、每个公共库都要用、又和业务无关的几样东西，全仓库只有这一份：

    uuid7()                      逻辑主键
    utcnow()                     当前时间（带时区的 UTC）
    iso()                        时间写成接口里的字符串（ISO 8601）
    RequestContext               一次请求 / 一次后台活的编号，写日志、往外调用时都从这里取
    AppError                     「有名字的错误」的基类：错误码、说明、细节、状态码
    encode_cursor()              游标分页：（时间，uuid）和给调用方的字符串互转

★ 没有任何依赖（连第三方包也没有），所以应用配置、定时任务这些公共库也能用它，不会绕成圈。
"""

from .clock import iso, utcnow
from .context import (
    REQUEST_ID_HEADER,
    RequestContext,
    background,
    current_context,
    entering,
    new_request_id,
    outbound_headers,
    parse_request_id,
)
from .cursor import InvalidCursor, decode_cursor, encode_cursor
from .errors import SYSTEM_BUSY, AppError
from .ids import uuid7

__all__ = [
    "REQUEST_ID_HEADER",
    "SYSTEM_BUSY",
    "AppError",
    "InvalidCursor",
    "RequestContext",
    "background",
    "current_context",
    "decode_cursor",
    "encode_cursor",
    "entering",
    "iso",
    "new_request_id",
    "outbound_headers",
    "parse_request_id",
    "utcnow",
    "uuid7",
]
