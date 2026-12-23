"""企业发布库（c4-model/dataplatform/code-outlet.html）：每个企业一个出口 —— 一个库、一组视图、一个
只读账号，登记到报表平台。

加工库里所有企业的数据是混在一起的，到这里才分开：视图里把企业编号写死，账号只看得到自己的库。
"""

from .model import Outlet, OutletStatus
from .readers import ReaderConnection, ReaderRegistry, ReportConnections
from .repository import ClosedTenants
from .service import OutletService
from .sync import OutletSync

__all__ = [
    "ClosedTenants",
    "Outlet",
    "OutletService",
    "OutletStatus",
    "OutletSync",
    "ReaderConnection",
    "ReaderRegistry",
    "ReportConnections",
]
