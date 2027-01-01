# AI TeamFlow（teamflow）

面向团队协作的 AI 工作流平台。团队把「先做什么、再做什么、谁来把关」写成流程模板，项目给模板角色配成员和数字员工；每个节点是一个 Agent 平台的数字员工会话，人在准出、准入时评审。设计见 `c4-model/teamflow/design-teamflow.html`。

人员与权限只走用户中心开放接口，智能体、会话、流程空间只走 Agent 平台的 HTTP 接口；和 atlas 其它业务包互不 import（根 pyproject 的 import-linter 守着）。

## 在本机跑

```bash
make up            # PostgreSQL、Redis
make tf-migrate
make tf-dev        # 后端 http://localhost:8040 和前端一起起
```

登录、权限要用户中心在跑；节点要真的跑起来，还要 Agent 服务。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/teamflow.yaml`，照 `config/teamflow.example.yaml` 写；集群里 `deploy/local/config/teamflow.yaml` |
| 系统参数（用户中心、Agent 平台的地址，通知多久发一次） | 本机 `python -m atlas_teamflow params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/teamflow.json` |
| 机密 | 数据库、Redis 的账号，运营接口的签名密钥：`deploy/services/teamflow.yaml` 的 `secrets` |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 节点在「进行中」，数字员工却一直没动静 | 投递器 `teamflow.dispatch_sweep`：指令发给 Agent 平台没有、对方回了什么（表 `tf_node_instruction`） |
| `ATLAS_ERROR`、`ATLAS_UNAVAILABLE` | Agent 平台的问题：用同一个编号查 `server` 的日志 |
| 数字员工说不能改表单 | 节点的对话里有没有「没有登记 MCP 服务 teamflow」的提示（有就登记 `deploy/server/mcp-teamflow.yaml`）；会话是不是在自动带上表单工具之前开的（退回重做沿用原来的会话，这样的会话没有）；节点是不是在评审中、被接管了；报 `NOT_NODE_AGENT` 时看 Agent 服务和 MCP 网关有没有配同一个身份凭据密钥（没配的话网关不写是谁在调用，流程服务认不出数字员工） |
| 通知没收到 | 定时任务 `teamflow.notify` 上次有没有报错；团队有没有配通知渠道 |
| 页面不自动更新，刷新才变 | Redis：几个实例靠它互相通知 |

## 用户中心登记

代码里只有判断用到的编码，不往用户中心登记。下面这些由运营人员在运营中心「系统 → 应用管理」里录入；编码必须和这里一致，名称、角色怎么组合可以按需调整。

**应用**

| 编码 | 名称 | 英文名称 | 入口地址 |
|---|---|---|---|
| `teamflow` | AI TeamFlow | AI TeamFlow | `/teamflow-ui` |

系统租户也要开通 TeamFlow：运营管理员在系统租户里维护流程市场、看定时任务，其余的人和别的企业一样用（TeamFlow 经开放接口 `GET /open/v1/tenants` 的 `is_system` 认系统租户）。

**操作码**（系统角色决定「能做哪类事」，对哪个团队做看团队数据权限）

| 模块 | 编码 | 名称 | 英文名称 | 还要的团队级别 |
|---|---|---|---|---|
| 团队 | `team:create` | 新建团队 | Teams / Create teams | — |
| 团队 | `team:config` | 团队配置（成员、数字员工、通知渠道） | Teams / Team settings (members, digital employees, notification channels) | Owner |
| 流程 | `flow:config` | 流程配置（流程模板、项目、给角色分配） | Flows / Flow settings (templates, projects, role assignments) | Owner |
| 流程 | `process:run` | 发起、执行、评审、上传、终止 | Flows / Start, run, review, upload to, and stop flows | 读写 |
| 流程 | `process:view` | 看流程、流程空间、追溯 | Flows / View flows, flow workspaces, and history | 只读 |

**数据编码**

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `Team` | 团队 | Teams | 一个团队一条数据：Owner = 团队管理员，读写 = 成员，只读 = 只能看；「全部团队」编码级授权 = 管本租户全部团队 |
| `FlowMarket` | 流程市场 | Flow market | 只用编码级授权：系统租户里有「读写」的人是运营管理员，能维护流程市场、看定时任务 |

**建议的内置角色**

| 编码 | 名称 | 英文名称 | 操作码 |
|---|---|---|---|
| `TF_TEAM_ADMIN` | 团队管理员 | Team administrator | `team:create`、`team:config`、`flow:config`、`process:run`、`process:view` |
| `TF_TEAM_MEMBER` | 团队成员 | Team member | `process:run`、`process:view` |

运营管理员不加角色：系统租户里的人，授「流程市场」编码级读写，再给 `TF_TEAM_MEMBER` 让他能登录 TeamFlow。

★ 模板角色（产品、开发……）是模板自己的概念，在模板的角色表里定义、在项目里分配给人，和这里的系统角色没有关系。

## 依赖 Agent 平台的接口

| 用途 | 接口 |
|---|---|
| 数字员工 | `GET /v1/agents`、`GET /v1/agents/{id}`、`GET/POST /v1/agents/{id}/grants`（以接入人的身份授「使用」） |
| 流程空间 | `POST /v1/app-workspaces`（按编号幂等）、`POST /v1/app-workspaces/release`（一次释放几个）、`…/files`（列、下载、上传、查） |
| 节点会话 | `POST /v1/threads`（`app_workspace` = 流程空间，`platform_services` = 表单工具）、`POST /v1/threads/{id}/runs`（幂等键 = 指令号）、`POST /v1/runs/{id}/cancel` |

## 流程表单与数字员工的表单工具

流程表单（字段 + 规则）是模板结构里的 `form`，见 `c4-model/teamflow/code-form.html`。数字员工经 MCP 网关调两个工具读、改表单：

| 工具 | 接口 | 说明 |
|---|---|---|
| `teamflow_get_form` | `GET /api/v1/processes/{id}/form` | 只读 |
| `teamflow_update_form` | `PATCH /api/v1/processes/{id}/form` | 按字段名称传；执行人在节点对话里确认后才调到这里 |

- 登记：`deploy/server/mcp-teamflow.yaml`（平台服务，REST 转换；`deploy/server/mcp-cutover.sh` 里一起登记）。
- 不用在数字员工上配：TeamFlow 建节点会话时带上 `platform_services: ["teamflow"]`，Agent 平台给这个会话的每一轮自动装上这两个工具。
- 网关转来的请求 `X-Auth-Uid` 是数字员工、`X-Uid` 是使用者、带 `X-Thread-Id`：TeamFlow 按会话号找节点，核对是这个节点锁定的数字员工，再按这个阶段的表单规则查。数字员工的用户 id 取自 `GET /v1/agents/{id}` 的 `digital_employee_uid`（接入、同步数字员工时记下）。

节点页的对话组件直连 Agent 平台（看对话、回答、浏览器接管、停止），不经 TeamFlow；只有开新 run 经 TeamFlow（`POST /api/v1/processes/{流程}/nodes/{节点}/messages`）。

## 在对话里建流程

智能平台的对话里，启用了「AI TeamFlow」技能的智能体用八个工具建模板、改模板、发布、配到项目、发起流程。
方案见 [teamflow-chat-design.html](../../../agent-platform/doc/design/teamflow-chat-design.html)，类图见 [code-outline.html](../../../c4-model/teamflow/code-outline.html)。

| 工具 | 接口（前缀 `/api/v1/outlines`） | 要什么 |
|---|---|---|
| `teamflow_find` | `GET /search` | 看得到的团队 |
| `teamflow_read_template` | `GET /template` | 团队只读以上 |
| `teamflow_read_project` | `GET /project` | 团队只读以上 |
| `teamflow_create_template` | `POST /templates` | `flow:config`，团队 Owner |
| `teamflow_update_template` | `PATCH /template` | 同上 |
| `teamflow_publish_template` | `POST /template/publish` | 同上 |
| `teamflow_configure_project` | `POST /project/roles` | 同上 |
| `teamflow_start_flow` | `POST /processes` | `process:run`，团队读写以上 |

- 登记：`deploy/server/mcp-teamflow-flows.yaml`，平台服务名 `teamflow-flows`；`deploy/server/mcp-cutover.sh` 里一起登记。
- 技能在 [teamflow/skill/](../../skill/README.md)，发布到技能市场。启用技能就带上这组工具，对应关系是 Agent 服务的系统参数 `skill.platform_services`。
- 只接以人为权限的调用（`X-Auth-Uid` 就是 `X-Uid`），数字员工调了返回 `PEOPLE_ONLY`。
- 返回里的链接由系统参数 `web.base_url` 拼成（TeamFlow 页面的完整地址，带路径前缀，例如 `https://atlas.example.com/teamflow-ui`）；没配就不给链接。
- 防重复按请求头 `X-Thread-Id`：同一段对话里同名的模板、同项目同模板同标题的流程，返回原来那一份。
- 改了接口的参数，登记文件和技能要一起改，`tests/test_outline_tools.py` 会比。

## 运维命令

| 命令 | 说明 |
|---|---|
| `python -m atlas_teamflow migrate` | 升级 TeamFlow 库（本服务的表 + 运营接口库的表） |
| `python -m atlas_teamflow serve` | 起 HTTP 服务（默认 :8040）；进程内跑投递器（开 run、取消 run）和通知器 |

## 测试

```bash
cd teamflow/services/teamflow
uv run pytest tests        # 数据库、Redis 是内存里的假的；用户中心、Agent 平台用内存实现（tests/fakes.py）
```
