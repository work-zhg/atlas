"""这个服务会回的错误码。没有自己的错误类型：转发不了时直接回 ErrorBody（relay、capability）。"""

from __future__ import annotations

from atlas_servicekit import ErrorCatalog

__all__ = ["CATALOG"]

#: 连接器回什么状态码就是什么
_REFUSED = (400, 403, 404, 409, 413, 500, 503)

#: 发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        "BAD_PATH": (400, "转发的路径里不能有点段、? 或 #"),
        "DEVICE_ERROR": (502, "电脑没有正常回答"),
        "DEVICE_OFFLINE": ((404, 503), "电脑不在线"),
        "DEVICE_REFUSED": (_REFUSED, "电脑拒绝了，或没做成；details.kind 是连接器自己的分类"),
        "DEVICE_TIMEOUT": (504, "电脑上的浏览器没有及时回答"),
        "INVALID_CODE": (400, "配对码无效或已过期"),
        "UNAVAILABLE": (503, "平台暂时不可用"),
        "UPSTREAM_UNREACHABLE": (502, "上游服务暂时不可用"),
    }
)
