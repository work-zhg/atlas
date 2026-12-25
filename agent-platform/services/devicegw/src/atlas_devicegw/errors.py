from __future__ import annotations

from atlas_servicekit import ErrorCatalog

__all__ = ["CATALOG"]

_REFUSED = (400, 403, 404, 409, 413, 500, 503)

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
