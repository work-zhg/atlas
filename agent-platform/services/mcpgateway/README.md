# MCP 网关（mcpgateway）

MCP 网关：MCP 服务的唯一入口——连 MCP Server、把 REST / gRPC 转成工具、API Key、按授权调用。设计见 `agent-platform/doc/design/mcp-design.html`，连接服务、工具说明、可用范围见 `agent-platform/doc/design/skill-mcp-manage-design.html`，C4 图见 `c4-model/mcpgateway/`。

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
| 401、403 | Key 停用或过期了；Key 没有这个服务或工具的授权（改了授权马上生效）；原因是 `holder_inactive` 的，是 Key 绑定的人、数字员工或企业停用了（停用最多 30 秒生效，重新启用马上恢复） |
| 工具列表是旧的 | 定时任务 `mcpgateway.tool_refresh` 会定期重拉；马上要就跑 `service refresh` |
| `KMS_*` | KMS 不可用，或密钥 `mcp.upstream` 没给这个调用方授权 |
| `CONNECT_FAILED` | 连接服务、换地址、换凭据时连不上。原因在 `details.problem`：`not_allowed` 是内网地址没放行，要加进启动配置 `upstream_allow_cidrs`；其余的页面上写了找谁处理 |
| 页面显示「连接失败」 | 凭据被拒绝一次，或连续 3 次连不上，就会标上；换了凭据、或下一次连上，自动恢复。只影响显示和提醒，不拦调用 |
| 同步以后有工具停用了 | 服务把这个工具改成了会删除数据的，网关自动停用，等管理员看过再启用。页面上有提示，点「知道了」才消失 |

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
| `McpServer` | MCP 服务 | MCP services | 一个 MCP 服务一条：Owner 授给人 = 负责人（能改可用范围）。Key 能用哪些工具不在这里，记在网关的 `mcp_key_scope` |

以前还有一个 `McpTool`（MCP 工具），现在不用录。已经录了的，等 `retire-stand-ins` 清完替身再停用它：搬旧 Key 的时候还要读。

**建议的内置角色**

| 编码 | 名称 | 英文名称 | 操作码 |
|---|---|---|---|
| `MCP_ADMIN` | MCP 管理员 | MCP administrator | `mcp:manage` |

MCP 管理员连接的服务，负责人就是自己。要改别人负责的服务的可用范围，先在用户中心拿到「全部 MCP 服务 · 所有者」这条数据权限，或让负责人把自己加进去。

## Key 归谁、能用什么

- 一把 Key 绑定一个用户中心的身份（`mcp_api_key.client_uid`）：个人 Key 绑定本人，智能体 Key 绑定它的数字员工。绑定以后不变。
- 能不能调只看 Key：公开的服务有效的 Key 都能用；需授权的看 `mcp_key_scope`，每次现查。绑定的人自己有什么权限不影响。
- 绑定的人停用，Key 跟着不能用。向用户中心确认「有效」的结果记 30 秒。
- 转发时写谁：带了「替谁调用」凭据的写凭据里的；个人 Key 写本人；智能体 Key 没带凭据就谁都不写。

以前每把 Key 在用户中心登记一个数字员工（替身），授权记在它上面。搬到上面这套分三步，都可以重复跑：

1. `atlas_agent bind-mcp-keys`：智能体平台把每个智能体的数字员工报过来。部署时自动跑。
2. `atlas_mcpgateway move-keys`：把替身的授权抄到 `mcp_key_scope`。部署时自动跑，没搬成的逐把写明原因，它们照旧按替身判断。
3. `atlas_mcpgateway retire-stand-ins`：全部搬完以后由人来跑。不带 `--yes` 只列出要注销哪些替身、哪些替身另外有别的权限；带 `--yes` 才注销，不能撤销。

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
python -m atlas_mcpgateway move-keys        # 旧 Key 的授权从用户中心搬到网关；部署时自动跑
python -m atlas_mcpgateway retire-stand-ins # 列出要注销的替身；核对以后加 --yes 注销
```

## 测试

```bash
uv run pytest agent-platform/services/mcpgateway/tests    # 数据库在内存里，假用户中心、假上游、LocalKms
```
