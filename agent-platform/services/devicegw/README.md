# 设备网关（devicegw）

让智能体用上使用者自己的电脑：电脑上装的连接器主动连上来，Agent 服务再经这条连接去跑 CLI、读文件、看浏览器画面。电脑上的
CLI 调模型、MCP、知识库也从这里走，它手里只有一轮对话有效的令牌，真的凭据由这里换上。
设计见 `agent-platform/doc/design/device-cli-design.html`、`device-browser-design.html`，C4 图见 `c4-model/agent/component-devicegw.html`。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_devicegw` | `agent-platform/services/devicegw/` |
| 连接器 `atlas-connect`（装在使用者电脑上） | `agent-platform/device/connector/` |
| 部署 | `deploy/services/devicegw.yaml`；网关 `infra-platform/gateway/routes.yaml` 的 `/device/` |

没有自己的业务表：谁在线、一轮对话能用什么，都记在 Redis 里；设备归谁由 Agent 服务管。

## 在本机跑

```bash
make up                                   # PostgreSQL（只存系统参数）、Redis
uv run python -m atlas_devicegw migrate
uv run python -m atlas_devicegw serve     # http://localhost:8095
```

配对、连接时要问 Agent 服务这台设备认不认，所以 Agent 服务也要在跑（地址是系统参数 `agent.base_url`）。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/devicegw.yaml`，照 `config/devicegw.example.yaml` 写；集群里 `deploy/local/config/devicegw.yaml` |
| 系统参数（Agent 服务的地址、连接器最低版本、多久没消息算断开） | 本机 `python -m atlas_devicegw params list` 看有哪些，`params seed -` 从标准输入写；部署后在 `/devicegw-ops-ui` 的「系统参数」改。初始值 `deploy/local/params/devicegw.json` |
| 机密 | 数据库、Redis 的账号，和 Agent 服务互认的令牌：`deploy/services/devicegw.yaml` 的 `secrets` |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 页面上设备「离线」 | 连接器还在不在跑、日志里最后一次断开的关闭码（下表） |
| 配对说「配对码无效」 | 配对码过期了，重新生成一个 |
| 设备反复上线下线 | 同一份凭据在两台电脑上用（关闭码 4409）；或电脑睡眠、网络不稳 |
| `DEVICE_TIMEOUT`、`DEVICE_ERROR` | 连接还在，但电脑没答上来：看电脑上连接器的日志 |
| `UPSTREAM_UNREACHABLE` | CLI 要调的模型平台、MCP 网关、知识库连不上 |

连接器断开时的关闭码：

| 关闭码 | 意思 | 连接器怎么做 |
|---|---|---|
| 4401 | 令牌无效，或设备已被吊销 | 不重连，要重新配对 |
| 4426 | 版本太旧（低于系统参数 `connector.min_version`） | 不重连，要升级 |
| 4409 | 同一台设备有新的连接 | 不重连 |
| 1013 | Agent 服务暂时问不到 | 过一会儿自己重连 |

## 接口

| 路径 | 给谁 | 怎么认 |
|---|---|---|
| `/pair`、`/connect` | 连接器，经 API 网关的 `/device/` | 配对码换设备令牌，之后认设备令牌 |
| `/u/{上游}/…` | 电脑上的 CLI | 这一轮对话的会话令牌 |
| `/internal/…` | Agent 服务，只在集群内 | 机密 `internal_token` |
| `/ops/v1/configs…` | 设备网关运营 | 运营中心的签名 |

API 网关对 `/device/` 不验登录，这里自己认令牌。完整的列表在 `api/app.py` 顶部。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-devicegw -- …`）

```bash
python -m atlas_devicegw migrate       # 部署时自动跑
python -m atlas_devicegw params list   # 系统参数和现在的值
```

## 测试

```bash
uv run pytest agent-platform/services/devicegw/tests      # Redis 在内存里，假的 Agent 服务
uv run pytest agent-platform/device/connector/tests       # 连接器
```
