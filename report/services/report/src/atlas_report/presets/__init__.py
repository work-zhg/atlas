"""系统预置：平台自己要看的看板，写在代码里，部署时装进平台企业（c4-model/report/code-ops.html）。

    spec.py             一个预置怎么写：数据集（几句 PromQL）、图、筛选器
    host_container.py   「主机与容器」
    installer.py        装：登记指标库的连接，再对照着写数据集和看板；内容没变就不动

页面上不能改预置的数据集和看板，要改就复制一份；改预置本身就改代码、重新部署。
"""

from .host_container import HOST_CONTAINER
from .installer import PresetInstaller
from .spec import PresetBoard

__all__ = ["BOARDS", "HOST_CONTAINER", "PresetBoard", "PresetInstaller"]

#: 部署时装哪些
BOARDS: tuple[PresetBoard, ...] = (HOST_CONTAINER,)
