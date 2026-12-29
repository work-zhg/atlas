# MCP 网关（mcpgateway）

MCP 网关：MCP 服务的唯一入口——连 MCP Server、把 REST / gRPC 转成工具、API Key、按授权调用。设计见 `agent-platform/doc/design/mcp-design.html`，C4 图见 `c4-model/mcpgateway/`。

## 在本机跑

```bash
make up               # PostgreSQL
make mcpgw-migrate
make mcpgw-serve      # http://localhost:8070
```

管理接口要自己带 `X-Uid`、`X-Tenant-Id`；调工具的 `/mcp` 用 API Key。存上游凭据要 KMS 在跑，判断权限要用户中心在跑。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/mcpgateway.yaml`，照 `config/mcpgateway.example.yaml` 写；集群里 `deploy/local/config/mcpgateway.yaml` |
| 系统参数（KMS、用户中心的地址，连上游的超时，多久重拉一次工具） | 本机 `python -m atlas_mcpgateway params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/mcpgateway.json` |
| 机密 | 数据库账号、运营接口的签名密钥、验「替谁调用」的密钥：`deploy/services/mcpgateway.yaml` 的 `secrets`。上游的凭据不在这里：在页面里填，交 KMS 加密存库 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 智能体说工具用不了 | 用同一个编号查日志：有「上游不可用」就是 MCP Server 那边的问题；一条都没有，说明请求没到网关 |
| 401、403 | Key 停用或过期了；Key 没有这个服务或工具的授权。改了授权最多 30 秒生效 |
| 工具列表是旧的 | 定时任务 `mcpgateway.tool_refresh` 会定期重拉；马上要就跑 `service refresh` |
| `KMS_*` | KMS 不可用，或密钥 `mcp.upstream` 没给这个调用方授权 |
| `UPSTREAM_ADDRESS` | 上游地址落在不许连的网段。内网的上游要在启动配置 `upstream_allow_cidrs` 里放行 |
| `DISCOVERY_FAILED` | 连上了但拉不到工具：上游的凭据，或地址少了路径 |

## 用户中心登记

代码里只有判断用到的编码（`atlas_mcpgateway/access/authorization.py`、`access/usercenter.py`），不往用户中心登记。下面这些由
运营人员在运营中心「系统 → 应用管理」里录入；编码必须和这里一致，名称、角色怎么组合可以按需调整。

**应用**

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `mcp-gateway` | MCP 网关 | MCP Gateway | MCP 服务的唯一入口：连 MCP Server、把 REST / gRPC 转成工具、API Key、按授权调用 |

应用编码由系统参数 `uc.app_code` 决定（默认 `mcp-gateway`，运营中心「系统参数」里改）。

**操作码**

| 模块 | 编码 | 名称 | 英文名称 |
|---|---|---|---|
| MCP 服务 | `mcp:manage` | 登记与停用 MCP 服务、改连接和工具、管理 API Key | MCP services / Register and disable MCP services, edit connections and tools, and manage API keys |

**数据编码**

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `McpServer` | MCP 服务 | MCP services | 一个 MCP 服务一条：只读授给 API Key = 能用全部工具（含以后新增的）；Owner 授给人 = 所有者（能给 Key 授权） |
| `McpTool` | MCP 工具 | MCP tools | 一个工具一条（服务名/工具名）：只读授给 API Key = 只能用这个工具；Owner 和服务的所有者保持一致 |

**建议的内置角色**

| 编码 | 名称 | 英文名称 | 操作码 |
|---|---|---|---|
| `MCP_ADMIN` | MCP 管理员 | MCP administrator | `mcp:manage` |

MCP 管理员要给不是自己的服务授权，还要在租户的用户中心里同时拿到「全部 MCP 服务 · 所有者」和
「全部 MCP 工具 · 所有者」两条数据权限（以前由 register-uc 把后一条跟着前一条同步，现在由租户
管理员一起授）。

## KMS 里的密钥

上游凭据、智能体 Key 原文交 KMS 加解密（`atlas_mcpgateway/kms.py`，c4-model/kms/design-kms.html 接入 4）。
密钥和调用方由 `deploy/local/apply.sh` 按 `deploy/local/kms-keys.json` 建好（只加不减）；也可以在运营中心「系统 → 密钥管理」里建。

| 密钥 | 存什么 | 调用方与操作 |
|---|---|---|
| `mcp.upstream` | 服务的上游凭据：Token、密码、client_secret、私钥（`credential_secret_kms`） | `mcp-gateway`：加密、解密、换新 |
| `mcp.client-key` | 智能体 Key 的原文，Atlas 来取（`mcp_api_key.secret_kms`） | `mcp-gateway`：加密、解密、换新 |

调用方是本服务的应用编码（系统参数 `uc.app_code`），KMS 地址是系统参数 `kms.url`。

- 上游凭据在调上游的那一刻才解（`UpstreamGateway.unseal`），明文缓存 5 分钟；解不开按上游不可用回给调用方。
- 认 Key 只按原文的摘要（`secret_digest`）。用户 Key 只在申请、重置时返回一次原文，不存。
- 每天把旧版本加密的密文换成主版本的（定时任务 `mcpgateway.kms_rewrap`）。
- 迁移期间新列为空才读旧列（明文的 `credential_secret`、`mcp_api_key.secret`）；
  `python -m atlas_mcpgateway kms-migrate` 把旧列搬到新列（apply.sh 每次部署都跑，搬完一次以后都是 0 条）。
  下个版本删旧列。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-mcpgateway -- …`）

```bash
python -m atlas_mcpgateway migrate          # 部署时自动跑
python -m atlas_mcpgateway service --help   # 登记、列出、刷新 MCP 服务
python -m atlas_mcpgateway kms-migrate      # 旧列的凭据搬到 KMS；部署时自动跑
```

## 测试

```bash
uv run pytest agent-platform/services/mcpgateway/tests    # 数据库在内存里，假用户中心、假上游、LocalKms
```
