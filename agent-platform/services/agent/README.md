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
| 系统参数（并发、租约、沙箱规格、各服务的地址） | 本机 `python -m atlas_agent params list` 看有哪些，`params seed -` 从标准输入写；部署后在 `/atlas-ops-ui` 的「系统参数」改。初始值 `deploy/local/params/agent.json` |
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

## 用户中心登记

代码里只有判断用到的编码（`atlas_agent/auth/catalog.py`），不往用户中心登记。下面这些由运营人员
在用户中心运营「应用目录」里录入；编码必须和这里一致，名称、模块、角色怎么组合可以按需调整。
知识库服务也按 Atlas 的编码判断（它属于 Atlas 应用），一并列在这里。

**应用**

| 编码 | 名称 | 入口地址 |
|---|---|---|
| `atlas` | Atlas | `/atlas` |

**操作码**

| 模块 | 编码 | 名称 | 谁在判断 |
|---|---|---|---|
| 对话 | `chat:use` | 使用对话 | 网页导航 |
| 智能体 | `agent:create` | 新建智能体 | atlas-server |
| 知识库 | `kb:create` | 新建知识库 | 知识库服务、网页 |
| 租户 | `settings:manage` | 租户设置（默认智能体、组织指令、系统功能模型、每人上限） | atlas-server |

**菜单**（前端按路径显示，编码、路径要和前端一致）

| 编码 | 名称 | 图标 | 路径 |
|---|---|---|---|
| `chat` | 对话 | 💬 | `/chat` |
| `agents` | 智能体 | 🤖 | `/agents` |
| `memories` | 记忆 | 🧠 | `/memories` |
| `knowledge` | 知识库 | 📚 | `/knowledge` |

**数据编码**

| 编码 | 名称 | 说明 |
|---|---|---|
| `AtlasAgent` | 智能体 | 一个智能体一条：使用（READ）/ 编辑（WRITE）/ 所有者（OWNER） |
| `AtlasKnowledgeBase` | 知识库 | 一个知识库一条：检索（READ）/ 编辑文档（WRITE）/ 所有者：删除、共享（OWNER） |

**建议的内置角色**

| 编码 | 名称 | 操作码 | 菜单 |
|---|---|---|---|
| `ATLAS_MEMBER` | 成员 | `chat:use` | 对话、智能体、记忆 |
| `ATLAS_BUILDER` | 构建者 | 成员 + `agent:create`、`kb:create` | 再加知识库 |
| `ATLAS_ADMIN` | 管理员 | 全部 | 全部 |

「管理全部智能体 / 知识库」不是操作码：在租户的用户中心里授数据权限「全部智能体 / 全部知识库 · Owner」。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-server -- …`）

`python -m atlas_agent --help` 列出全部，每条加 `--help` 看参数。迁移、写系统参数的初始值由部署自动跑，不用手动执行。

## 测试

```bash
uv run pytest agent-platform/services/agent/tests    # 数据库、Redis 在内存里，模型是按剧本回答的假模型
make smoke                                           # 部署以后的冒烟，会真的调模型
```

智能体答得好不好由评测看：[bench](../../bench/README.md)。
