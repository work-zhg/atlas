"""MCP 工具接入（doc/mcp-design.html 第二版）：Atlas 只连自研 MCP 网关。

三条边界：
1. **只经 MCP 网关**：服务、工具定义都从网关读；调用经网关、带这个智能体的 API Key。
   Atlas 不自己发现工具，不持有上游凭据。
2. **只做远程**（Streamable HTTP），不在平台里拉起 stdio 进程。
3. **engine 不认识 MCP**：这里把工具解析成 ToolSpec（contracts/tools.py）以 extra_tools 注入。

  gateway.py    网关的内部接口：元数据（GatewayCatalog）、智能体的 Key 能用什么（AgentAccess）
  catalog.py    目录的形状：工具定义、服务快照、目录协议
  config.py     网关上的一个服务、连它的 MCP 客户端
  toolset.py    原生、CLI 的入口：这一段能用哪些 MCP 工具 / 服务
  admission.py  三道闸门：Key 的授权、工具停用、定义变化
  native.py     native agent 的装配与调用链（FastMCP client）
  session.py    一个 Run 段的会话复用、Key、「用不了」的记忆
  arguments.py  调用前的参数校验
  acp.py        acp 会话的下发（网关地址 + 智能体 Key）

命名规则（三种名字）在 atlas_engine/contracts/mcp_naming.py —— 装配（runtime/assemble.py）
要用它，spec 里的 mcp:服务:工具 也按它写。
"""

from atlas_engine.contracts.mcp_naming import MCP_PREFIX, model_name, parse_tool_id, tool_id

from .catalog import McpCatalog, McpToolDef, McpUnavailable, ServerSnapshot
from .config import McpServerConfig
from .gateway import (
    AgentAccess,
    GatewayCatalog,
    GatewayRejected,
    GatewayUnavailable,
    make_mcp_catalog,
    mcp_agent_access,
    provision_service,
)
from .native import CallContext, MissingTool, NativeMcpTools
from .review import ReviewIndex, review_status
from .session import KeyAuth, SegmentSessions
from .toolset import McpToolset

__all__ = [
    "MCP_PREFIX",
    "AgentAccess",
    "CallContext",
    "GatewayCatalog",
    "GatewayRejected",
    "GatewayUnavailable",
    "KeyAuth",
    "McpCatalog",
    "McpServerConfig",
    "McpToolDef",
    "McpToolset",
    "McpUnavailable",
    "MissingTool",
    "NativeMcpTools",
    "ReviewIndex",
    "SegmentSessions",
    "ServerSnapshot",
    "make_mcp_catalog",
    "mcp_agent_access",
    "model_name",
    "parse_tool_id",
    "provision_service",
    "review_status",
    "tool_id",
]
