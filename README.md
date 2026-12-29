# Atlas

企业内部的智能体平台。在控制台里配置智能体——模型、提示词、工具、技能、知识库、子智能体——然后与它多轮对话。
每一轮里模型说了什么、调了哪些工具、派了哪些子智能体、写了哪些文件，都作为一条有序的事件流实时推给前端；
刷新页面、断线重连都能从断点接着看。

智能体有两种跑法：

- **原生智能体**：在 Agent 服务的进程里跑（基于 LangGraph 的内核），Shell 命令在隔离的沙箱里执行。
- **CLI 智能体**：Claude Code 这类外部 CLI 跑在会话 Pod 里（每个会话一个），由 Pod 里的 bridge 接成平台的执行后端。

仓库里还有和它平级的产品：**用户中心**（统一登录、组织与权限）、**AI TeamFlow**（让智能体作为团队成员参与研发流程）、**运营中心**（管平台本身）、
**密钥管理**、**代码仓库**、**数据平台**和**报表平台**。所有产品都按租户（企业）隔离数据。

![Atlas 演示：挂起提问、审批、记忆、知识库、MCP、委派、本机智能体、浏览器接管](.github/assets/atlas-demo.gif)

8 个场景的片段（29 秒）：挂起提问、手动审批、记忆、知识库问答、MCP 调用、委派给 Claude Code、本机智能体、浏览器接管登录。

<!-- 完整视频（6 分钟）：在 GitHub 网页上编辑本文件，把 atlas-overview-github.mp4 拖到这一行下面，生成的 https://github.com/user-attachments/assets/… 地址单独占一行，就会显示播放器 -->
https://github.com/user-attachments/assets/5eb70f21-fed7-4550-ae41-092f46537028

> **架构图**在 [`c4-model/`](c4-model/)：每个系统一套 C4 图，从系统上下文、容器、组件、按领域拆的代码图，到关键场景的时序图和部署图。
> 都是单文件 HTML，浏览器直接打开。

---

## 系统组成

表里的端口是本机开发用的。集群里后端服务都监听 8080，地址是 `http://atlas-<进程>.atlas-system.svc.cluster.local:8080`。

### Agent 平台（`agent-platform/`）

| 服务 | 目录 · 包 | 端口 | 做什么 |
|---|---|---|---|
| Agent 服务 | `services/agent` · `atlas_agent` | 8000 | 智能体、会话、run；原生和 CLI 两种运行时；运行事件经 Redis Stream 推成 SSE |
| 控制台 | `web`（Next.js） | 3000 | 会话工作台、智能体编辑器，以及技能、知识库、模型、MCP 的管理页 |
| 技能应用 | `services/skill` · `atlas_skill` | 8020 | 技能包的上传、检查、审查、发布、停用和下架 |
| 知识库服务 | `services/knowledge` · `atlas_knowledge` | 8050 | 文档入库（Celery worker）与混合检索；权限只到库：公有的企业里人人可读，私有的看授权 |
| 记忆服务 | `services/memory` · `atlas_memory` | 8060 | 按作用域（目前是「用户」）保存跨会话记忆，带修订历史 |
| MCP 网关 | `services/mcpgateway` · `atlas_mcpgateway` | 8070 | 所有 MCP 调用的唯一入口：代理 MCP Server，把 REST / gRPC 转成工具，按 API Key 授权 |
| 模型平台 | `services/modelgateway` · `atlas_modelgateway` | 8090 / 8091 | 管理平台管账号、模型与线路、私有模型授权和 API Key；模型网关按 Key 选线路直连供应商 |
| 设备网关 | `services/devicegw` · `atlas_devicegw` | 8095 | 用户电脑和平台之间唯一的门：接住连接器的长连接，转发会话、文件和浏览器画面，替设备保管凭据 |
| bridge | `pod/bridge` · `atlas_bridge` | — | 会话 Pod 里的 1 号进程：一头连 Agent 服务（WebSocket），一头连 CLI（ACP over stdio） |
| 浏览器守护 | `pod/browserd` · `atlas_browserd` | — | 沙箱里、或用户电脑上的浏览器：拉起并看着 Chromium，给智能体提供 `browser` 命令，人能接管 |
| 连接器 | `device/connector` · `atlas_connector` | — | 装在用户电脑上，让智能体在本机的项目目录里干活；主动连出，不开端口 |
| 手机 App | `mobile`（Expo） | — | 手机上看会话、发消息、审批 |
| 评测 | `bench` · `atlas_bench` | — | RAG 评测和 Agent 评测（含 Terminal-Bench 2），只经各服务的公开接口 |

库（不单独部署）：

| 库 | 目录 | 说明 |
|---|---|---|
| `atlas_engine` | `agent-platform/libs/engine` | 原生智能体的运行时：contracts（能力协议）← kernel（图和中间件）← runtime；纯库，不碰 Web 框架和数据库 |
| `atlas_host`、`atlas_acp`、`atlas_jsonrpc` | `agent-platform/libs/` | Agent 服务 ⇄ bridge ⇄ CLI 之间的协议；要装进 Pod 镜像，不依赖本仓库的其它包 |
| `atlas_devicelink` | `agent-platform/libs/devicelink` | 连接器 ⇄ 设备网关：一条连接上同时跑多个会话和文件通道 |

### 其他产品

| 产品 | 目录 · 包 | 端口 | 说明 |
|---|---|---|---|
| 用户中心 | `usercenter/` · `atlas_usercenter` | 8030，前端 3100 | 用户、组织、租户与权限的唯一数据源，也是统一登录的地方；各应用经开放接口 `/open/v1` 取授权。见 [usercenter/README.md](usercenter/README.md) |
| AI TeamFlow | `teamflow/` · `atlas_teamflow` | 8040，前端 3200 | 让智能体作为团队成员参与研发流程。见 [teamflow/README.md](teamflow/README.md) |
| 运营中心 | `opscenter/` · `atlas_opscenter` | 8100，前端 3300 | 平台方用：开通和关闭企业、自助注册、开通模板，各系统的参数、任务和操作审计。模型市场、技能市场这类只属于一个系统的页面，代码在各产品的 `ops-web/`，也在它的菜单里 |
| 密钥管理 | `kms/` · `atlas_kms` | 8110 | 替各应用加密、解密要取回原文的机密（模型供应商的 Key、智能体的凭据）；页面在运营中心「系统 → 密钥管理」，代码是 `kms/ops-web/`，端口 3324 |
| 代码仓库 | `coderepo/` · `atlas_coderepo` | 8120，前端 3500 | 统一管理各代码托管实例上的账号、SSH 公钥和项目角色 |
| 报表平台 | `report/` · `atlas_report` | 8130，前端 3600 | 接企业的数据源，做数据集、图表和看板 |
| 消息服务 | `message/` · `atlas_message` | 8170，前端 3700 | 机器人在这里创建，别的系统选用它来收发消息，不用各自接钉钉；员工在它的页面上验证自己的渠道账号 |
| Wiki | `wiki/` · `atlas_wiki` | 8180，前端 3800 | 企业的文件库：文件存在 Git 仓库里，网页上看、搜、上传、撤销，在智能平台的对话里改，也可以拉到本机改。见 [wiki/services/wiki/README.md](wiki/services/wiki/README.md) |
| 数据平台 | `dataplatform/` · `atlas_dataplatform` | 8140 | 每天把业务数据搬进分析库、加工成主题表，按企业分开后登记到报表平台；页面在运营中心「数据平台」里，代码是 `dataplatform/ops-web/`，端口 3320 |
| 监控告警 | `monitoring/` · `atlas_monitoring` | 8150 | 配告警规则和通知渠道，规则下发给 Prometheus，按通知策略发送；页面是 `monitoring/ops-web/`，端口 3322 |
| 日志查询 | `logquery/` · `atlas_logquery` | 8160 | 按请求 ID 查一次请求在各服务里的日志；页面在监控告警的「日志」菜单里，代码是 `logquery/ops-web/`，端口 3323 |

### 公共库

| 库 | 目录 | 说明 |
|---|---|---|
| `atlas_servicekit` | `infra-platform/libs/servicekit` | 服务底座：读配置、日志、指标、翻译错误、连库、起停、命令行，每个后端服务都用 |
| `atlas_base` | `…/base` | 最底下一层：编号、时间、请求上下文、错误的基类 |
| `atlas_tenancy` | `…/tenancy` | 租户隔离：查询自动按当前租户过滤，缺了租户就报错 |
| `atlas_ucclient`、`atlas_kmsclient`、`atlas_opsapi` | `…/ucclient`、`…/kmsclient`、`…/opsapi` | 接用户中心、密钥管理、运营中心 |
| `atlas_appconfig`、`atlas_jobs` | `…/appconfig`、`…/jobs` | 嵌进服务里的应用配置和定时任务，都带管理接口 |
| `atlas_redis`、`atlas_redislock`、`atlas_notices` | `…/redis`、`…/redislock`、`…/notices` | Redis 客户端、分布式锁、跨副本通知 |
| `atlas_objectstore`、`atlas_kube`、`atlas_netguard`、`atlas_lifecycle`、`atlas_dataexport` | `…/` | 对象存储、K8s 接口、出站地址守卫、服务起停、给数据平台的导出视图 |
| `@atlas/site` | `packages/` | 每个站点的 Next 配置、地址里的编号；线上是静态文件，由一个 Nginx 发 |
| `@atlas/web-core`、`@atlas/ui` | `packages/` | 前端请求和登录（所有前端和手机 App 共用）；页面骨架、表格、报错、图标 |
| `@atlas/ops-ui` | `packages/` | 运营页面共用的菜单、外壳、登录和模块权限、系统参数 / 系统任务页 |
| `@atlas/chat-ui`、`@atlas/shell-ui` | `packages/` | 对话组件；应用外壳（顶栏、菜单、切换应用） |
| `@atlas/appconfig-ui`、`@atlas/jobs-ui`、`@atlas/mcp-forms-ui`、`@atlas/model-params-ui` | `packages/` | 嵌进各应用的管理界面和表单 |

---

## 架构

```mermaid
flowchart LR
  user["员工<br/>浏览器 · 手机 App"]
  pc["员工电脑上的连接器"]
  gw["API 网关（OpenResty）<br/>验登录 JWT · 写身份请求头"]
  uc["用户中心"]
  ops["运营中心"]
  kms["密钥管理"]

  subgraph ap["Agent 平台"]
    web["控制台"]
    agent["Agent 服务"]
    dgw["设备网关"]
    skill["技能应用"]
    kb["知识库服务"]
    mem["记忆服务"]
    mcp["MCP 网关"]
    mp["模型平台<br/>+ 模型网关"]
  end

  osb["OpenSandbox"]
  sbx["Shell 沙箱<br/>（原生智能体）"]
  pod["会话 Pod<br/>bridge + CLI"]
  pg[("PostgreSQL")]
  redis[("Redis")]
  oss[("对象存储<br/>工作空间 · 技能包 · 文档")]
  up["上游 MCP / REST / gRPC"]
  llm["模型供应商"]

  user --> gw
  pc -->|"长连接"| gw
  gw --> uc & ops & web & agent & dgw
  agent <-->|"本机会话"| dgw
  agent -->|"取 Key、调模型"| mp
  agent --> mcp & kb & mem & skill
  agent -->|"建沙箱、建会话 Pod"| osb
  osb --> sbx & pod
  agent -->|"执行命令"| sbx
  agent -->|"WebSocket"| pod
  pod -->|"调模型、MCP"| mp & mcp
  agent & mp & mcp -->|"加密、解密机密"| kms
  ops -->|"开通、关闭企业"| ap
  agent --> pg & redis
  sbx & pod -->|"挂载 /data"| oss
  mcp --> up
  mp --> llm
```

图里省略了：各服务都有自己的库（同一个 PostgreSQL 实例上的不同 database）、都向用户中心判权限；控制台的管理页经 API 网关直接调技能、知识库、模型、MCP 各自的管理接口；
以及 TeamFlow、代码仓库、报表平台、数据平台（见各自的 C4 图）。

### 贯穿全局的约定

- **一轮 run 怎么跑**：`POST /threads/{id}/runs` 立刻返回 `202 {run_id}`，执行器在后台跑完整轮。事件先写进 Redis Stream 再推成 SSE，
  游标是事件序号，断线重连自动补发缺口。终态先落库，再发 `run.finished`。不设到点结束的超时：等审批、等用户回答时挂起，回来接着跑。
- **身份**：登录在用户中心，发一枚短期 JWT；宿主机上的 API 网关在本地验签（不用每次问用户中心），通过后写入 `X-Uid`、`X-Tenant-Id`，外部带来的身份请求头一律丢弃。
  服务之间内网免令牌，身份在请求头里透传：`X-Uid` 是谁在用，`X-Auth-Uid` 是按谁的权限判，`X-Caller-App` 是哪个应用在调。
  权限都在用户中心：操作码管「能不能做这类事」，数据权限管「对哪些数据」。
- **租户**：每个企业一个租户，表里都有租户编号，查询由 `atlas_tenancy` 自动过滤。企业的开通、停用、关闭只在运营中心和用户中心，业务服务不记租户状态。
- **参数**：运行参数在应用配置里（运营中心可改，立即生效），代码里声明类型和默认值；环境变量只放部署才知道的东西（连哪个库、口令从哪读）。要取回原文的机密都经密钥管理加密。
- **外部能力都是独立服务，Agent 服务只经 HTTP 调用**：模型只经模型网关（每个智能体一把客户端 Key，由模型平台分配模型）；
  MCP 只经 MCP 网关（上游凭据只在网关里）；技能、知识库、记忆各是一个服务。
- **隔离执行**：Shell 沙箱和会话 Pod 都由 [OpenSandbox](https://github.com/opensandbox-group/OpenSandbox) 创建。工作空间在对象存储里，按人（或数字员工）隔离，
  经 S3 CSI 挂进 Pod 的 `/data`；业务应用（如 TeamFlow）给的目录挂在 `/space`。令牌、账号密码在出口处注入，沙箱里看不到；SSH 私钥、文件写进 HOME，随 Pod 消失。
- **依赖方向由 import-linter 守**（`make arch`）：`atlas_engine` 是纯库；bridge 只认 ACP、不认识 Agent 服务；`atlas_acp` 是叶子；
  Agent 服务只能用技能应用的 `schemas`；各产品之间只经接口调用，互不 import。
- **可观测性**：各服务只把 OTLP 发给 OTel Collector，由它分流：Jaeger 看调用链路，Langfuse 看模型调用。

---

## 核心能力

- **过程可见、可回放**：待办清单、每次工具调用的入参和结果、子智能体的边界、文件产物、token 用量，按序实时推送，断线可续。
- **智能体配置与版本**：编辑器自动存草稿，可以先调试预览，点「发布」才出新版本；历史会话钉在当时的版本上；可以按使用者的权限跑，也可以按智能体自己的数字员工身份跑。
- **子智能体**：主智能体把子任务整个交给另一个智能体，在独立的上下文里执行，只拿回结论；子智能体持有自己的会话，再次委派时接着上次的上下文。
- **本机智能体**：在自己电脑上装连接器，智能体就能在本机的项目目录里读写文件、执行命令，也能用本机的浏览器。
- **人工确认与需求澄清**：高风险工具执行前挂起等人确认，拒绝不会终止本轮，智能体可以换个办法继续；智能体也可以反过来向用户提问。
- **上下文管理**：接近上下文窗口时压缩，并告诉用户「这里压缩过」；原始消息一条不丢。
- **技能、知识库、记忆、MCP**：技能按 `(slug, 版本)` 引用、建会话时拷进会话；知识库只在使用者能读的库里检索；记忆跨会话保留；MCP 工具和内置工具走同一套审批。
- **评测**：RAG 评测（含 C-MTEB 数据集导入）和 Agent 评测（含 Terminal-Bench 2），见 [agent-platform/bench/README.md](agent-platform/bench/README.md)。

---

## 目录结构

```
agent-platform/            Agent 平台（Atlas）
├── services/              后端服务，各自独立部署：agent、skill、knowledge、memory、mcpgateway、modelgateway、devicegw
├── libs/                  纯库：engine、host、acp、jsonrpc、devicelink
├── pod/                   跑在沙箱和会话 Pod 里的：bridge、browserd
├── device/connector/      装在用户电脑上的连接器
├── web/                   控制台
├── ops-web/               有自己运营页面的服务：atlas、skill、modelgateway、memory
├── mobile/                手机 App（Expo，依赖单独安装）
├── bench/                 评测（atlas_bench）
├── doc/                   设计文档与原型（design/、prototype/、principles/）
└── tests/                 Agent 服务、engine、bridge 的测试
usercenter/  teamflow/  opscenter/  kms/  coderepo/  report/  message/  dataplatform/  monitoring/  logquery/
                           其他产品：services/<名>（后端）、web/（前端；密钥管理、数据平台、监控告警、日志查询没有）、ops-web/（给平台运营人员的页面，有的才有）
infra-platform/
├── gateway/               API 网关：路由表、Lua、配置生成器
├── accounts/              部署时跑的一次性任务：给每个服务建库、建账号、换口令
└── libs/                  公共 Python 库（见「公共库」）
packages/                  公共前端包
website/                   官网，线上的根地址 /；一个 HTML 文件，不用构建
deploy/services/           每个服务怎么部署（几行差异）；deploy/charts/ 是共用的 Helm 模板
deploy/local/              本机 K8s（Docker Desktop）的依赖、参数初始值和脚本
deploy/server/             部署到服务器的脚本（单节点 K8s）
docker/                    镜像怎么构建：app（所有 Python 服务共用）、frontends、bridge、sandbox、csi-s3 等
c4-model/                  各系统的 C4 架构图
skills/                    Claude Code 技能（c4-model：按规则生成上面那些 C4 图）
scripts/                   构建、验证用的零散脚本
```

Python 是一个 uv workspace（根目录 `pyproject.toml` 列出全部成员），前端是一个 pnpm workspace（`pnpm-workspace.yaml`；手机 App 单独安装）。
服务目录和包同名（`services/agent` 即 `atlas_agent`），每个服务都是 `python -m atlas_xxx <子命令>`：`serve`、`migrate` 等。

## 技术栈

Python 3.13 · FastAPI · SQLAlchemy（async）· Alembic · LangGraph · Celery · PostgreSQL 16 · Redis 7 · Qdrant · MinIO / S3 · StarRocks ·
MCP · OpenSandbox · Kubernetes · Helm · OpenResty · OpenTelemetry · Next.js · React · Ant Design · Expo

---

## 本机开发

需要：Python 3.13 和 [uv](https://docs.astral.sh/uv/)、Node.js 和 pnpm、Docker Desktop（开启 Kubernetes）、kubectl、helm。

### 1. 依赖服务和依赖包

```bash
cp .env.example .env    # 本机开发、部署脚本用的变量，说明见文件里的注释
                        # 服务自己的配置也可以写成 config/<服务>.yaml，模板是同目录的 .example.yaml
make up                 # PostgreSQL :5433 · Redis :6380 · MinIO :9000（控制台 :9001）· Qdrant :6333
                        # · OTel Collector :4318 · Jaeger :16686；各服务的库和 MinIO 的桶自动建好
make sync               # Python 依赖
make web-install        # 前端依赖
```

端口刻意避开了标准端口，免得和本机已有的 PostgreSQL、Redis 冲突。可选：起 Langfuse（:3001），Collector 同时换成分流到 Langfuse 的配置：

```bash
OTEL_COLLECTOR_CONFIG=collector-langfuse.yaml docker compose --profile langfuse up -d
```

### 2. 在本机 K8s 里跑全套

所有服务都跑在 Pod 里，依赖服务用宿主上 `make up` 起的那些；登录和身份请求头只有经过 API 网关才有（宿主机上的 OpenResty，`infra-platform/gateway`）。

```bash
# 镜像：每个服务一个，全部页面合成一个（deploy/images.yaml）；没变的不重新构建
uv run --script scripts/images.py build
docker build -f docker/bridge/Dockerfile -t atlas-cli-bridge:0.4.0 .
deploy/local/egress-rules.sh && docker build -t atlas-egress:release-1.1.1 docker/egress
docker build --target proxy -t atlas-egress-cli:release-1.1.1 docker/egress

deploy/local/opensandbox.sh     # OpenSandbox：CSI 驱动、控制器、lifecycle server
deploy/local/apply.sh           # 全部服务和页面：只更新变了的，没起来的自动退回；库的迁移也在里面
                                # 只看要更新什么：apply.sh plan；只更新几个：apply.sh report kms
```

第一次还要在用户中心建首个超级管理员；各应用的应用目录（操作码、菜单、数据编码、内置角色）由运营人员在运营中心录入（各服务 README「用户中心登记」，没录之前它们调用户中心会 403）：

```bash
kubectl -n atlas-system exec deploy/atlas-usercenter -- python -m atlas_usercenter bootstrap \
  --company 星海科技 --account admin --name 管理员 --email admin@example.com   # 临时密码只输出这一次
# 浏览器打开 http://localhost:8080/uc/login，用临时密码登录、改密码
```

只调试单个服务时也可以在宿主上直接起（`make serve`、`make skill-serve`、`make memory-serve` 等，见 `Makefile`），这时要自己在请求里带 `X-Uid`。

### 3. 检查与测试

```bash
make lint          # ruff
make arch          # 依赖方向（import-linter）
make hooks         # 提交前自动查格式和密钥（每个克隆跑一次就行）
make types         # 类型检查（mypy）
make api-types     # 改了接口以后重新生成前端用的类型（结果要提交；api-types-check 只查不改）
make test COV=--cov   # 测试覆盖率：同样不许变低
make web-check     # 前端类型检查
make smoke         # 部署后的冒烟（会真实调用模型）
make regress       # Agent 评测 L1 回归，和基线比较
```

测试**按目录跑**，都是单元测试：不用起数据库、Redis、Docker，也不联网。

```bash
uv run pytest agent-platform/services/agent/tests
uv run pytest agent-platform/services/knowledge/tests
uv run pytest usercenter/services/usercenter/tests     # 各服务的测试各自一个目录
```

数据库、Redis 换成内存里的假的，对外的连接一律拒绝（`infra-platform/testing/`，根 `pyproject.toml` 的 pytest 配置里启用）。
假的数据库按 SQLAlchemy 的语句结构算结果，不执行 SQL：并发锁、排序规则、视图、迁移里的 SQL 对不对，单元测试看不出来。
迁移另有检查：`make migrations-check` 在真的 PostgreSQL 上把每个服务从空库迁移到最新，建出来的表要和代码里的模型一样（CI 也跑）。

> 几个目录不要放进同一条 `pytest`：各服务的 `conftest.py` 同名，会互相顶掉。跑全部用 `make test`，它一个目录一个进程、几个同时跑。

---

## 部署到服务器

目标是单节点 K8s，服务器地址写在 `.env` 的 `ATLAS_SERVER_IP`。依赖服务（PostgreSQL、Redis、MinIO、Qdrant、OTel Collector、Jaeger、Langfuse）放在 `atlas-infra`，
平台服务在 `atlas-system`，沙箱和会话 Pod 在 `atlas-sbx`、`atlas-cli`。对外入口是宿主机上的 API 网关（`deploy/server/gateway.sh`）。

```bash
deploy/server/images.sh           # 沙箱、CLI 的镜像在这里构建，第三方镜像在这里拉（third）
deploy/server/deploy.sh           # 全部：依赖服务 → OpenSandbox → 服务和页面 → API 网关 → 首个超级管理员
deploy/server/deploy.sh app       # 改了代码之后：只更新变了的服务和页面；没起来的自动退回上一版
deploy/server/deploy.sh plan      # 只看要更新哪些、为什么
```

服务和页面的镜像不在服务器上构建：合并进 main、检查都过了，GitHub Actions 只构建内容变了的那几个，扫漏洞、签名、放进镜像仓库
（清单 `deploy/images.yaml`，算法 `scripts/images.py`）。`deploy.sh` 按当前代码算出该用哪个，核对签名后部署。
部署写法所有服务共用一份模板（`deploy/charts/`），每个服务只写自己不同的几行（`deploy/services/`）；本机和服务器用的是同一套，差别只在依赖服务的地址。

---

## 文档

- **开发指南**：[`docs/guides/`](docs/guides/)（新建服务、后端和前端规范、审查规则、写设计文档、提交和部署）；按「要做什么事」查，看 [`CLAUDE.md`](CLAUDE.md)。
- **架构**：[`c4-model/`](c4-model/)，每个系统一个目录。里面有 `system-context.html`、`container.html`、`component-*.html`、`code-*.html`（按领域拆）、
  `dynamic/`（时序图）；跨组件的设计另有一张总入口 `design-*.html`，讲原理、列出相关的图。
  图上画的默认都已经实现；还没做的，类的 `source`、图的 `description` 写「还没有实现」，表写 `planned`。类名、文件、表结构和代码对不上时 CI 会报（`make c4`）。
  画法规则在 [`skills/c4-model/`](skills/c4-model/SKILL.md)。
- **设计文档**：[`agent-platform/doc/design/`](agent-platform/doc/design/)，讲为什么这样做；和 C4 图不一致时以 C4 图为准。
  原型在 [`agent-platform/doc/prototype/`](agent-platform/doc/prototype/)，LangGraph、OpenSandbox 的原理笔记在 [`agent-platform/doc/principles/`](agent-platform/doc/principles/)。
- **各产品**：[用户中心](usercenter/README.md)、[AI TeamFlow](teamflow/README.md)、[评测](agent-platform/bench/README.md)。

---

## 许可

[MIT](./LICENSE)
