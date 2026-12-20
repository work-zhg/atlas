"""出站地址守卫（SSRF 防护）：租户填的地址，平台替它去连之前，地址不能指向平台自己的网络。

平台内部服务之间凭请求头上的身份互相信任；租户能让平台去连内部地址，就等于借平台冒充别人。
MCP 网关（上游）、模型平台（供应商）、报表（分析库）、Atlas（用户填的 SSH 主机）都用这一份：

    policy.py    AddressPolicy：哪些地址不能连（只连公网 + 放行名单，或只拒绝名单里的网段）
    guard.py     AddressGuard：解析域名、逐个检查全部 IP；给出检查过的 IP 让调用方直接连
    pinning.py   PinnedBackend / pin()：httpx（及 httpx2）在建 TCP 连接那一刻解析、检查、
                 直接连检查过的 IP —— 不给「先查后连」两次解析之间改 DNS 的机会（DNS 重绑定）

平台自己的网段（Pod、Service、节点）由部署注入，不在代码里猜常见网段。
"""

from .guard import (
    AddressBlocked,
    AddressError,
    AddressGuard,
    AddressUnresolvable,
    Resolver,
    host_port,
)
from .pinning import PinnedBackend, pin
from .policy import LOCAL_NETWORKS, AddressPolicy, IPAddress, Network

__all__ = [
    "LOCAL_NETWORKS",
    "AddressBlocked",
    "AddressError",
    "AddressGuard",
    "AddressPolicy",
    "AddressUnresolvable",
    "IPAddress",
    "Network",
    "PinnedBackend",
    "Resolver",
    "host_port",
    "pin",
]
