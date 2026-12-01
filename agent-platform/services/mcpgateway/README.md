# atlas-mcpgateway

MCP 网关：MCP 服务的唯一入口——连 MCP Server、把 REST / gRPC 转成工具、API Key、按授权调用。

## 用户中心登记

代码里只有判断用到的编码（`atlas_mcpgateway/access/authorization.py`、`access/usercenter.py`），不往用户中心登记。下面这些由
运营人员在运营中心「应用目录」里录入；编码必须和这里一致，名称、角色怎么组合可以按需调整。

**应用**

| 编码 | 名称 | 说明 |
|---|---|---|
| `mcp-gateway` | MCP 网关 | MCP 服务的唯一入口：连 MCP Server、把 REST / gRPC 转成工具、API Key、按授权调用 |

应用编码由配置 `ATLAS_MCPGW_UC_APP_CODE` 决定（默认 `mcp-gateway`）。

**操作码**

| 模块 | 编码 | 名称 |
|---|---|---|
| MCP 服务 | `mcp:manage` | 登记与停用 MCP 服务、改连接和工具、管理 API Key |

**数据编码**

| 编码 | 名称 | 说明 |
|---|---|---|
| `McpServer` | MCP 服务 | 一个 MCP 服务一条：只读授给 API Key = 能用全部工具（含以后新增的）；Owner 授给人 = 所有者（能给 Key 授权） |
| `McpTool` | MCP 工具 | 一个工具一条（服务名/工具名）：只读授给 API Key = 只能用这个工具；Owner 和服务的所有者保持一致 |

**建议的内置角色**

| 编码 | 名称 | 操作码 |
|---|---|---|
| `MCP_ADMIN` | MCP 管理员 | `mcp:manage` |

MCP 管理员要给不是自己的服务授权，还要在租户的用户中心里同时拿到「全部 MCP 服务 · 所有者」和
「全部 MCP 工具 · 所有者」两条数据权限（以前由 register-uc 把后一条跟着前一条同步，现在由租户
管理员一起授）。

## KMS 里的密钥

上游凭据、智能体 Key 原文交 KMS 加解密（`atlas_mcpgateway/kms.py`，c4-model/kms/design-kms.html 接入 4）。
密钥和调用方由 `deploy/local/apply.sh` 按 `deploy/local/kms-keys.json` 建好（只加不减）；也可以在 kms-ui 里建。

| 密钥 | 存什么 | 调用方与操作 |
|---|---|---|
| `mcp.upstream` | 服务的上游凭据：Token、密码、client_secret、私钥（`credential_secret_kms`） | `mcp-gateway`：加密、解密、换新 |
| `mcp.client-key` | 智能体 Key 的原文，Atlas 来取（`mcp_api_key.secret_kms`） | `mcp-gateway`：加密、解密、换新 |

调用方是本服务的应用编码（`ATLAS_MCPGW_UC_APP_CODE`），KMS 地址是 `ATLAS_MCPGW_KMS_URL`。

- 上游凭据在调上游的那一刻才解（`UpstreamGateway.unseal`），明文缓存 5 分钟；解不开按上游不可用回给调用方。
- 认 Key 只按原文的摘要（`secret_digest`）。用户 Key 只在申请、重置时返回一次原文，不存。
- 每天把旧版本加密的密文换成主版本的（定时任务 `mcpgateway.kms_rewrap`）。
- 迁移期间新列为空才读旧列（明文的 `credential_secret`、`mcp_api_key.secret`）；
  `python -m atlas_mcpgateway kms-migrate` 把旧列搬到新列（apply.sh 每次部署都跑，搬完一次以后都是 0 条）。
  下个版本删旧列。
