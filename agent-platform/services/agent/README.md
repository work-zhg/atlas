# Agent 服务（agent）

Atlas 的服务端：智能体、会话、执行器、沙箱、运营接口。部署名是 `atlas-server`。C4 图见 `c4-model/agent/`，设计稿在 `agent-platform/doc/design/`。

## 在本机跑

```bash
make up            # PostgreSQL、Redis、MinIO
make migrate       # 升级库
make serve         # http://localhost:8000，改了代码自动重启
```

★ 本机 K8s 里已经有 Agent 服务时，先在 `config/agent.yaml` 里写 `server_role: api`：否则它会接走集群里在跑的任务、参与回收沙箱。

直接调接口要自己带 `X-Uid`、`X-Tenant-Id`（平时由 API 网关写）。真的跑一轮对话还要用户中心、模型平台；用到沙箱、技能、知识库、记忆时要对应的服务。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/agent.yaml`，照 `config/agent.example.yaml` 写；集群里 `deploy/local/config/agent.yaml` |
| 系统参数（并发、租约、沙箱规格、各服务的地址） | 本机 `python -m atlas_agent params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/agent.json` |
| 机密 | 数据库、Redis、对象存储的账号，沙箱平台的密钥，浏览器登录态的密钥：`deploy/services/agent.yaml` 的 `secrets` |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 一轮对话一直「排队中」 | 兜底任务 `agent.run_recovery` 有没有在跑；这个实例同时执行的数满了没有（系统参数 `run.max_concurrent`） |
| 跑到一半换了实例接着跑 | 正常：原来那个实例停机，或它的租约到期（`run.lease_s`）。频繁出现就看 Pod 是不是老在重启 |
| 模型报错 | 用同一个编号查 `llmgateway` 的日志，见 [模型平台](../modelgateway/README.md) 的同一节 |
| 沙箱起不来 | `kubectl -n atlas-sbx get pods`（CLI 智能体是 `atlas-cli`），再看 `opensandbox-system` 里的控制器 |
| `CAPABILITY_UNAVAILABLE` | 智能体挂的技能、MCP、知识库所在的服务连不上，提示里写了是哪一个 |
| `STREAMS_BUSY` | 同时看实时输出的连接太多，过几秒自己恢复；经常出现就加副本 |
| 部署失败、旧的还在跑 | 看迁移：`kubectl -n atlas-system logs job/atlas-agent-migrate` |

### 没收到智能体的提醒

提醒由定时任务 `agent.reminders` 每 5 秒找一遍再发，每一条在 `reminder` 表里都有一行（留 7 天）。按对话编号查 `status` 和 `reason`：

| 看到什么 | 说明 |
|---|---|
| 没有这一行 | 没到该提醒的时候：等待不满 `reminder.wait_s`、运行不满 `reminder.min_run_s`、自己点了停止、对话是别的应用、聊天软件或定时任务开的 |
| `skipped` + `seen` / `handled` / `off` | 本人看过了 / 已经处理了 / 在「个性化 › 通知方式」里关了这一类 |
| `skipped` + `no_bot` | 智能体和默认智能体都没有可用的机器人：到智能体编辑页选择，或在消息服务里检查凭据 |
| `skipped` + `refused` / `expired` | 消息服务不收 / 一天内都没连上消息服务 |
| `pending`，`attempts` 一直涨 | 消息服务连不上，查 `message.url` |
| `pending`，`next_at` 在几小时以后 | 本人设了免打扰，时段结束再发 |
| `sent` | 已经交给消息服务，到它的「消息记录」页看有没有送到 |

消息里的链接用 `web.base_url` 拼，没填就不带链接。

### 定时任务到点没跑、没收到通知

到点、开跑、跟进都由 `agent.schedules` 做，发到渠道由 `agent.notifications` 做，都是每个副本每 5 秒一遍。按任务编号从前往后查三张表：

| 看哪里 | 看到什么 | 说明 |
|---|---|---|
| `scheduled_task` | `next_at` 是空的 | 停着，原因在 `paused_because`：`owner` 本人停的、`once_done` 只跑一次、`agent_gone` 智能体用不了、`device_gone` 电脑解除绑定 |
| | `next_at` 早就过了 | `agent.schedules` 没在跑 |
| `scheduled_task_fire` | `skipped` | `busy` 上次还在跑、`waiting` 上次在等本人处理、`no_access` 本人没有权限（停用也是这个） |
| | `not_started` | `device_offline` 电脑不在线、`bad_settings` 模型或执行方式不支持了、`system_busy` 一小时里一直没能开始，看日志 |
| | `pending`，`attempts` 一直涨 | 开对话失败，在重试；按触发编号查日志 |
| `notification` | 没有这一行 | 智能体没有用「通知我」，或这个标识说过了（`scheduled_task_told`）；连续失败只通知第一次 |
| | `sent_at` 是空的 | 还在攒，这次运行停下来或结束时发 |
| `notification_delivery` | 没有这一行 | 任务里没勾这个渠道，只有站内通知 |
| | `skipped` / `merged` | 发之前本人已经看过或处理过 / 并进了免打扰结束后的汇总 |
| | `failed` | `no_bot` 没有可用的机器人、`refused` 消息服务不收、`undelivered` 没送到本人（`problem` 里有原文）、`expired` 一天内没发出去 |

最短间隔、每人最多启用几个、记录留多久是系统参数 `schedule.min_interval_minutes`、`schedule.max_enabled_per_user`、`schedule.keep_days`。

## 用户中心登记

代码里只有判断用到的编码（`atlas_agent/auth/catalog.py`），不往用户中心登记。下面这些由运营人员
在运营中心「系统 → 应用管理」里录入；编码必须和这里一致，名称、模块、角色怎么组合可以按需调整。
知识库服务也按 Atlas 的编码判断（它属于 Atlas 应用），一并列在这里。

**应用**

| 编码 | 名称 | 英文名称 | 入口地址 |
|---|---|---|---|
| `atlas` | Atlas | Atlas | `/atlas` |

**操作码**

| 模块 | 编码 | 名称 | 英文名称 | 谁在判断 |
|---|---|---|---|---|
| 对话 | `chat:use` | 使用对话 | Chats / Use chats | 网页导航 |
| 智能体 | `agent:create` | 新建智能体 | Agents / Create agents | atlas-server |
| 知识库 | `kb:create` | 新建知识库 | Knowledge bases / Create knowledge bases | 知识库服务、网页 |
| 租户 | `settings:manage` | 租户设置（默认智能体、组织指令、系统功能模型、每人上限） | Organization / Organization settings | atlas-server |

**菜单**（前端按路径显示，编码、路径要和前端一致）

| 编码 | 名称 | 英文名称 | 图标 | 路径 |
|---|---|---|---|---|
| `chat` | 对话 | Chats | 💬 | `/chat` |
| `agents` | 智能体 | Agents | 🤖 | `/agents` |
| `memories` | 记忆 | Memories | 🧠 | `/memories` |
| `knowledge` | 知识库 | Knowledge bases | 📚 | `/knowledge` |

**数据编码**

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `AtlasAgent` | 智能体 | Agents | 一个智能体一条：使用（READ）/ 编辑（WRITE）/ 所有者（OWNER） |
| `AtlasKnowledgeBase` | 知识库 | Knowledge bases | 一个知识库一条：检索（READ）/ 编辑文档（WRITE）/ 所有者：删除、共享（OWNER） |

**建议的内置角色**

| 编码 | 名称 | 英文名称 | 操作码 | 菜单 |
|---|---|---|---|---|
| `ATLAS_MEMBER` | 成员 | Member | `chat:use` | 对话、智能体、记忆 |
| `ATLAS_BUILDER` | 构建者 | Builder | 成员 + `agent:create`、`kb:create` | 再加知识库 |
| `ATLAS_ADMIN` | 管理员 | Administrator | 全部 | 全部 |

「管理全部智能体 / 知识库」不是操作码：在租户的用户中心里授数据权限「全部智能体 / 全部知识库 · Owner」。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-server -- …`）

`python -m atlas_agent --help` 列出全部，每条加 `--help` 看参数。迁移、写系统参数的初始值由部署自动跑，不用手动执行。

## 测试

```bash
uv run pytest agent-platform/services/agent/tests    # 数据库、Redis 在内存里，模型是按剧本回答的假模型
make smoke                                           # 部署以后的冒烟，会真的调模型
```

智能体答得好不好由评测看：[bench](../../bench/README.md)。
