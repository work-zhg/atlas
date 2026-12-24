# 循环调用外部接口 / 循环操作数据库：存量排查（2026-12-21）

> **状态（2026-12-22）：代码已全部改完，已合并 main（1e0df0c）并部署到日本服务器。** P2、P3、前端都改了。
>
> - 确实要一个个来的（各自一个事务、不同的外部目标、对方没有批量接口），循环上面写了 `# 逐个：<理由>`。
> - 检查做成了 `scripts/check_conventions.py`（`make conventions`，进了 CI）：循环 / 推导式 / `gather` 里逐个 `await`，没写理由就报错。没用 semgrep，少一个依赖。

规则（code-design-review skill，code.md B7）：**不允许**循环调用外部接口，也**不允许**循环操作数据库；`gather`、`Promise.all` 并发发出多个单条请求也算。一律用批量接口（数据库用 `IN`、join、批量写；对方没有批量接口就先补）。

## 结论

问题普遍存在，不是个别写法：列表接口逐行补查附加信息、管理操作逐个对象调用，是全平台的默认写法。约 110 处要改（前端 8 处）：

- **查用户中心权限 / 用户的**单独在 `uc-permission-batch-20261221.md`（MCP 智能体 Key 页 15 秒就是其中一条），本文不重复，只在表里引用编号。
- 其余按根因分三类：
  1. **列表、详情逐行补查**（逐行查库，或逐行调另一个服务）：用户中心的授权快照、数据列表、组织成员；TeamFlow 的项目 / 模板 / 流程详情；MCP 服务列表；前端表格每行一个请求。
  2. **装配、运行时逐个取**：Atlas 每段运行逐个 MCP 服务取工具快照、逐个技能取目录；每轮记忆逐个作用域；Run 结束逐个技能写使用记录；凭据投递逐把解密。
  3. **管理、维护操作逐个对象**：批量删文档、改授权、开通企业、对账回收沙箱、一次性迁移命令。

建议先做 P2（请求路径上、次数随数据增长），P3 在改到相关代码时顺手改。

## 怎么查的

- 范围：各服务 `src/` 下的生产代码（Atlas、知识库、MCP 网关、模型平台、记忆、技能、设备网关、用户中心、运营中心、TeamFlow、代码仓库、报表、KMS、infra-platform/libs、engine、pod、device），7 个前端和 packages。不含 tests、demo、bench、迁移、部署脚本。
- 后端：语法树扫描「对一组对象 for / 推导式循环、每次 `await` 一次调用」和「`gather` 包着单条调用」，共 476 处候选；去掉 sleep / 队列 / 流读写后 449 处，逐个按函数和调用对象核实，关键的打开上下文确认。
- 前端：扫 `for … of` 里 `await` 请求、`Promise.all(… .map(请求))`、`useQueries`，以及「组件里有带变量的 `useQuery`、又在表格 render / `.map` 里按行渲染」。
- 方法是按模式扫 + 抽查核实，不是逐行审；P3 和「不算」的判断有少量没逐个打开（标了待确认）。

## 定级

| 级别 | 条件 |
|---|---|
| P1 | 已经出了问题（MCP 智能体 Key 页 15 秒，见权限 issue M1） |
| P2 | 在请求路径上（页面、接口、每轮对话、每段运行），次数随数据增长 |
| P3 | 后台任务、一次性命令、管理操作，或次数固定且很少。规则上同样不允许，改到相关代码时一并改 |

## 问题一览（P2）

### 用户中心（它是全平台的下游，内部逐行查库会被所有系统放大）

| # | 位置 | 场景 | 每次循环做什么 | 改法 |
|---|---|---|---|---|
| U-1 | `perm/effective.py:118` `effective_roles` | **授权快照**（各系统每人 30 秒取一次） | 逐条授权查来源、角色；岗位授权再逐个查岗位、岗位的角色 | 授权 join 角色、岗位、岗位角色一次查出 |
| U-2 | `perm/effective.py:256` `expand_subjects` | 角色持有人、授权列表 | 逐行查部门成员 | 按部门 `IN` 一次查 |
| U-3 | `perm/data.py:280` `list` | 「权限 › 数据」单条数据列表 | 每行查 acl、再查 Owner 名字（一页 50 行 ≈ 100 次） | 一页的 acl、名字各一次 |
| U-4 | `perm/data.py:411` `detail`、`:717` `open_holders` | 数据详情；开放接口 holders（TeamFlow 团队成员靠它） | 逐个持有人查授权来源 | 一次查全部来源再分组 |
| U-5 | `perm/data.py:609` `open_write_batch`、`:197` `_upsert`、`:167` `_subjects` | 开放接口**批量写**授权（名为批量，内部逐条） | 逐个主体查、逐条 upsert | 主体一次查；`INSERT … ON CONFLICT` 一次写 |
| U-6 | `api/org.py:125` `members` | 组织架构成员列表 | 逐人查岗位 | 一页的人一次查岗位 |
| U-7 | `api/users.py:259`、`:297`、`:308` | 用户详情 | 逐个应用算能否访问、算授权快照；逐条数据查级别 | 按用户一次算全部应用；级别批量 |
| U-8 | `api/apps.py:141–156` `list_roles`（运营接口 `api/ops.py:519` 同） | 「权限 › 角色」 | 逐个角色查持有人、操作 | 按角色 `IN` 一次查 |
| U-9 | `perm/service.py:114` `describe`、`:350`、`:426–446` `list` | 「权限 › 授权」、岗位授权 | 逐条授权描述；逐个岗位查角色、展开主体 | 一次 join |
| U-10 | `perm/service.py:245–270` `add` | 授权（多个主体一次提交） | 逐个主体查、写 | 一次查、批量写 |

### TeamFlow

| # | 位置 | 场景 | 每次循环做什么 | 改法 |
|---|---|---|---|---|
| T-1 | `api/flow.py:184–194` `get_process` | 流程详情 | **每个节点查 4 次**：协作会话、打开的评审、最新提交、能否发消息 | 按流程一次查全部节点的这 4 类 |
| T-2 | `api/flow.py:128–130` `list_processes` | 流程列表 | 逐条流程查节点（角色解析见权限 issue T2） | 节点按流程 `IN` 一次查；列表分页 |
| T-3 | `api/mgmt.py:285–286` `list_templates` | 模板列表 | 逐个模板查最新发布版、草稿 | 一次查 |
| T-4 | `api/mgmt.py:414` `market_listing` | 流程市场 | 逐个上架模板查统计 | 一次聚合 |
| T-5 | `api/mgmt.py:499–503` `list_projects` | 项目列表 | 逐个项目查待办、运行中流程数 | 一次聚合（`GROUP BY project`） |
| T-6 | `api/mgmt.py:527–546` `get_project` | 项目详情 | 逐个绑定的模板查模板、最新版、角色分配、运行中数 | 一次查 |
| T-7 | `api/mgmt.py:611`、`projects/service.py:401` `launchable` | 能发起的流程 | 逐个模板查 | `IN` 一次 |
| T-8 | `projects/service.py:190` `agents_on_form_templates` | 团队数字员工列表 | 逐个模板查最新版 | 一次查 |
| T-9 | `inbox/notifier.py:136` `_deliver` | 发通知（每次流程推进） | 逐个收件人插一行 | 多行 `INSERT` |
| T-10 | `teams/service.py:273` `sync_agents`、`:314` `grant_use` | 团队数字员工同步、授权使用 | 逐个智能体调 Atlas | Atlas 补批量接口（按 id 批量取详情、批量共享） |

### Atlas

| # | 位置 | 场景 | 每次循环做什么 | 改法 |
|---|---|---|---|---|
| A-1 | `providers/mcp/native.py:460` `tools_for`；`providers/mcp/cli.py:77`；`services/meta.py:235`；`services/spec_refs.py:143` | **每段运行装配工具**；CLI 装配；编辑器；保存智能体 | 逐个 MCP 服务向网关取快照（4 处同一写法） | MCP 网关补「按服务名批量取快照」，四处共用 |
| A-2 | `providers/filesystem/skill_copy.py:121` `resolve_skills`；`services/spec_refs.py:88–93` `_pin_skills` | **装配技能**；保存智能体（主智能体和每个 SubAgent 各一遍） | 逐个技能向技能服务取目录 | 技能服务补「按 slug@版本 批量取」 |
| A-3 | `memory/runtime.py:262` `turn` | **每轮对话** | 逐个记忆作用域取目录 | 记忆服务补批量取目录 |
| A-4 | `repositories/skill_usage.py:60` `_record` | **每个 Run 结束** | 逐个用到的技能 upsert 一行 | 多行 upsert |
| A-5 | `credentials/store/service.py:336` `open` | **投递凭据**（会话开始） | 逐把凭据调 KMS 解密 | KMS 补批量解密 |
| A-6 | `credentials/delivery/__init__.py:111` `touch` | 投递凭据 | 逐把更新「最近使用」 | 一条 `UPDATE … WHERE IN` |
| A-7 | `api/v1/credentials.py:162` `_site_map`；`credentials/sites/service.py:173` `resolve` | 凭据列表 | `resolve([ref])` 本身支持批量却逐个调；内部再逐个 ref 调解析器 | 一次调；按来源分组批量解析 |
| A-8 | `api/v1/credentials.py:297`、`:371`、`:494` | 凭据页（共享给数字员工、登记到实例、校验所有者） | 逐个员工 / 实例 / 所有者调用 | 批量 |
| A-9 | `device/sessions.py:383` `statuses` | 设备列表 | 逐台设备向设备网关查在线 | 设备网关补批量在线查询 |
| A-10 | `executor/continuation.py:202–205`、`executor/segment.py:298–306` | 挂起后恢复（等多个审批 / SubAgent） | 逐个等待项查审批状态、子运行、结果 | `IN` 一次查 |

### 其余服务

| # | 位置 | 场景 | 每次循环做什么 | 改法 |
|---|---|---|---|---|
| M-1 | MCP 网关 `api/admin.py:213–219` `list_services`；`api/internal.py:60`、`:85` | 服务列表；Atlas 取元数据 | 逐个服务查工具 | 工具按服务 `IN` 一次查 |
| K-1 | 知识库 `document/documents.py:593–601` `delete` | 批量删除文档 | 每篇：Redis 标记、向量库删、查库 2 次、删行、删文件 | Redis pipeline；向量库按文档 id 列表删；`DELETE … WHERE IN`；文件按前缀删 |
| K-2 | 知识库 `segment/segments.py:150` `_rebuild_children`；`index/loader.py:287–289` `remove_segments` | 重分子块；删分段 | 逐行 ORM delete（flush 时逐行 `DELETE`） | 一条 `DELETE … WHERE IN` |
| K-3 | 知识库 `document/documents.py:478–491` `supersede`、`:552` `retry`、`:562` | 新版本替换旧文档；重试 | 逐篇写库 / Redis / 同步向量 payload | 批量 |
| ME-1 | 记忆 `store.py:432–433` `write`、`:571` `move`、`:799–800` `undo`、`:941` | **每次记忆写入** | 逐个条目号查条目、查当前版本；逐条删修订 | 条目号 `IN` 一次查；批量删 |

### 前端（每行一个请求）

| # | 位置 | 场景 | 改法 |
|---|---|---|---|
| F-1 | 用户中心 `components/data.tsx` `TypeAclSummary` | 「权限 › 数据」整类授权表，每类数据一个请求（**f0a3223 刚引入**） | 用权限 issue 的 U3 一次取，或 `/data-types` 给管理员带上授权摘要 |
| F-2 | 用户中心 `components/grantPickers.tsx:21` | 授权弹窗：逐个应用取角色 | 一个接口返回全部应用的角色 |
| F-3 | 运营中心 `capacity/page.tsx:122` `UsedOf` | 份额页：每个单独定份额的企业一个用量请求 | 各系统补「多个企业的用量」批量接口；表格分页 |
| F-4 | TeamFlow `team/page.tsx:96` `FormToolsHint` | 团队页：逐个数字员工取详情 | 团队数字员工列表直接带 `has_form_tools` |
| F-5 | TeamFlow `components/StartFlowModal.tsx:44` | 发起流程：逐个模板取版本结构 | 项目绑定里带步骤概要，或批量取版本 |
| F-6 | Atlas `api/memories.ts:177` `useSourceThreads` | 记忆页：逐个出处会话取详情 | Atlas 补「按 id 批量取会话」 |

## P3（后台、一次性、管理操作、次数固定）

| 服务 | 位置（场景） |
|---|---|
| 用户中心 | `builtin.py:132–185`（启动同步内置目录）；`app/service.py:301–326` `sync_catalog`（运营同步应用目录）；`tenant/service.py:415–421` `_enable_apps`；`org/service.py:181` `manager_of`、`:433` `move_in`；`api/apps.py:68–96`、`:223`，`api/ops.py:302`、`:399`、`:481`（应用数少）；`api/auth.py:432` `my_apps`（应用切换，应用数少）；`perm/data.py:894` `add_type_acl` |
| Atlas | 沙箱对账 / 回收：`maintainer.py:228–251`、`sandbox/base/lifecycle/runtime.py:297–533`、`sandbox/provisioning/service.py:348–381`、`sandbox/native/__init__.py:316`、`sandbox/session_pod/__init__.py:567–581`、`browser/host.py:155–156`、`:376`（OpenSandbox 有按标签列出，先列一次再在本地比对）；`services/run.py:296`（取消后代：按层 `IN`）；`executor/scheduling.py:530`（续租锁：Redis pipeline）；`executor/context.py:42`、`executor/tool_surface.py:197`（沙箱里逐个文件读 / 删）；`services/service_models.py:151`；`api/v1/memories.py:395`、`memory/runtime.py:148`、`:373`、`memory/backfill.py:135–386`；`credentials/repo/service.py:298–311`、`credentials/store/service.py:306`、`credentials/sites/service.py:203–208`、`repositories/sandbox_account.py:137`、`browser/login.py:443`；KMS 逐条加解密：`kms.py:155`、`ops/setup.py:363–406`；开通企业：`ops/setup.py:562`、`:714`、`:779–781`、`ops/capacity.py:174–175`；命令行：`__main__.py:199`、`auth/reassign.py:33–45` |
| 知识库 | `document/runner.py:113`、`index/versions.py:220`（逐行 `redis.exists` → `MGET` / pipeline）；`index/versions.py:280–306`（重建索引逐篇）；`retrieval/service.py:71`、`document/documents.py:59`（删库时逐行）；`retrieval/pipeline.py:134`（逐个门槛 key 读系统参数，固定 3 个） |
| TeamFlow | 流程引擎按依赖 / 节点逐个：`process/service.py:411`、`:445–447`、`:496`、`:697`、`:929`；`space/service.py:112`（删企业逐个释放工作空间）；`collab/service.py:101` |
| MCP 网关 | `catalog/provision.py:42`（登记服务逐个工具写库）；`api/admin.py:838`；`__main__.py:173`、`:253`（命令行） |
| 模型平台 | `market.py:368`、`:458`（逐个模型 / 企业添加）；`shared/sync.py:139`、`shared/health.py:156`、`notify.py:78`（逐个 Redis key → `MGET` / pipeline） |
| 运营中心 | `tenants.py:401` `_brief`（企业列表里有进行中操作的逐个查步骤）、`:436–439`；`access.py:288–291`（同步系统租户的应用） |
| 代码仓库 | `grants/service.py:144` `accounts.ensure`（逐个主体查库）；`accounts/service.py:283–309` `block_all`；`api/internal.py:72–82`；`api/admin.py:298`、`:415`（成员里离职的人逐个向用户中心取）；`api/admin.py:601` |
| 报表 | `ops/lifecycle.py:76`（逐个 key 删 → `UNLINK` 批量）；`dashboards/export.py:50`（逐个图表查库绑定） |
| KMS | `access/grants.py:185–187`；`bootstrap.py:71–108`（启动按清单）；`infra-platform/libs/kmsclient/rewrap.py:47`（gather 逐条 rewrap → KMS 补批量 rewrap） |
| 技能 | `market/service.py:201–219`（新企业逐个安装技能） |
| 设备网关 | `capability.py:97` |
| 应用配置库 | `infra-platform/libs/appconfig/service.py:83–102`（**每个服务启动**逐个 key 查库登记）、`:226–229` `seed` |
| 前端 | Atlas `features/workspace/uploads.tsx:69`（上传文件夹逐个建目录） |

## 查过、不算问题的

| 看到的 | 为什么不算 |
|---|---|
| `range(_MAX_ATTEMPTS)`、`(1, 2)`、`range(8)`、`range(retries + 1)` 等 | 重试，不是对一组对象 |
| `range(0, len(x), batch)`、`range(MAX_BATCHES)`、`pages` / `all_pages` / `all_users` | 每次处理一批 / 一页，本身就是批量 |
| 固定的步骤、钩子、表清单（`steps`、`self._addons`、`_PURGE_BEFORE_USERS`、`(ChildChunk, Segment, ProcessRule)`、事件 handler） | 不是数据，数量不随数据增长 |
| 逐个**不同的外部目标**：MCP 网关刷新各上游服务（`maintainer.py:54`）、gRPC 反射、地址校验逐个目标、模型市场逐个探测上游（`jobs.py:157`）、运营中心逐个系统取用量（`tenants/[id]` 的 `UsageRows` / `QuotaCard`）、逐个 IP 连接（`netguard`） | 目标各不相同，没有可合并的批量接口 |
| 第三方没有批量接口：Gitea 逐个成员加协作者、逐个组织取成员（`grants/service.py:145`、`grants/sources.py:57–64`、`gitea.py:323–326`） | 对方 API 就是单条的；`gitea.py:317` 逐个协作者取权限**待确认**（列表接口可能已带权限） |
| 对象存储、本地文件逐个对象（`documents.py:332`、`runner.py:354`、`skill_copy.py:170`、`sandbox/exec/__init__.py:648`） | 对象存储按对象读写；本地 IO |
| 流式逐个事件（`executor/segment.py:489`、`:522`、engine `runner.py:431`） | 事件一个一个产生，按事件处理是流水线本身 |
| 知识库逐个向量集合召回、逐个子问题召回（`retrieval/pipeline.py:666`、`:896`、`:1009`、`:1034–1046`）；逐个向量模型编码查询（`:968`，已按模型去重） | 不同集合 / 不同查询；集合合并见「知识库共用 collection」设计 |
| 每个库的几个向量版本（`index/loader.py:103–204`、`segments.py:240`、`:325`） | 一个库最多两三个版本（新旧索引并存） |
| `executor/scheduling.py:458`、`:478`；运营中心 `tenants.py:838`；KMS `jobs.py:43–94` | 每个 run / 开通操作 / 密钥单独抢锁、单独事务，是设计要求（抢到一个处理一个） |
| 模型平台 `gateway/metering.py:213–221` | 按企业分组批量写；逐条只在批量失败时隔离坏数据 |
| 报表 `dashboards/service.py:409` `can_read` | 本地判断，看不了才查一次 Owner |
| `agent-platform/pod/bridge/testing/*`、browserd 逐个 origin、connector 逐个 bridge 停止 | 测试替身；逐个页面 / 进程本身 |

## 先做哪些

1. 用户中心 U-1（授权快照，全平台热路径）、U-3、U-5、U-6，和权限 issue 的 U1–U3 一起做。
2. Atlas A-1–A-5（每段运行、每轮对话都走），需要 MCP 网关、技能、记忆、KMS 各补一个批量接口。
3. TeamFlow T-1–T-9、前端 F-1–F-6、知识库 K-1、K-2、记忆 ME-1。
4. P3 改到相关代码时顺手改。

另外建议把这条规则做成 CI 检查（ruff 没有现成规则，可用 semgrep 自定义：`for` / 推导式里 `await` 了 `session.*` 或已知客户端方法；`gather(*(… for …))`），新代码不再出现。
