# 查权限逐个调用户中心 → 改批量；列表分页（2026-12-21）

> **状态（2026-12-22）：代码已全部改完，已合并 main（1e0df0c）并部署到日本服务器。** U1–U6、第三节、第四节的读和写都改了。线上部署后量过：智能体 Key 列表 9–12 秒 → 50–70 毫秒（207 把逐把核对一致）；用户详情的授权快照 3.3–3.8 秒 → 约 80 毫秒。
>
> 部署顺序：用户中心最先（后端和前端一起），其余服务依赖它的新接口。

起因：线上「MCP › 智能体 Key」页（`/atlas-ui/mcp/agent-keys`）加载要 15 秒。

规则（已写进 code-design-review skill，code.md B7）：

- **不允许**循环调用外部接口，也**不允许**循环操作数据库；并发发出多个单条请求（`gather`）也算。对方没有批量接口就先补。
- 数据会增长的列表必须服务端分页；只有数据量小、以后大概率也不会多的才可以不分页，代码里写明理由。

## 一、根因（MCP 智能体 Key 页）

`GET /mcp/api/v1/keys?key_type=client`（`agent-platform/services/mcpgateway/src/atlas_mcpgateway/api/admin.py:709`）：

1. Key 一次全部取出，不分页（`keys/service.py:98`），线上 207 把客户端 Key。
2. `_with_grants`（`admin.py:639`）对每把 Key `asyncio.gather` 一次判权，每把问用户中心两次（`/open/v1/data-permissions/accessible`，McpServer、McpTool，`access/usercenter.py:252`）→ 一次 414 个请求，没有并发上限，用户中心 2 个进程排队。
3. 判权缓存（进程内，`uc.perm_cache_ttl_s` 30 秒）本来是给调用链路判权用的，列表复用了它：命中 20 ms，过期后 4 s；服务器构建镜像时 16 s。

实测：API 网关日志 12-21 13:12:40 这个接口 16.2 s、13:15:30 9.2 s，同时段 `/me` 0.1–0.6 s；服务器上连调 5 次：4176 / 24 / 20 / 22 / 19 ms。

## 二、用户中心要补的批量读接口

现在只有批量写（`POST /open/v1/data-permissions/batch`），读都是一个一个的。补：

| # | 接口（名字详细设计时定） | 用途 | 给谁用 |
|---|---|---|---|
| U1 | 多个主体在某编码上能访问哪些数据：`{data_code, user_ids[], min, scope}` → `{user_id: [data_id, …]}` | 一页 Key 的授权；一批 Key 的有效模型 | MCP 网关、模型平台 |
| U2 | 一个人对多条数据的级别：`{data_code, data_ids[], user_id}` → `{data_id: level}` | 绑定的多个库能不能读；团队列表里每个团队的级别 | 知识库、TeamFlow |
| U3 | 多条数据的授权列表：`{data_code, data_ids[]}` → `{data_id: [acl…]}` | 服务的工具级授权；私有模型的授权 | MCP 网关、模型平台 |
| U4 | 一个人在多个编码上的整类授权级别：`{user_id, data_codes[]}` → `{data_code: level}` | 判「能不能管全部 xx」 | Atlas、TeamFlow |
| U5 | 按 id 批量取用户：`ids[]` → 用户列表 | 显示名 | 知识库、TeamFlow |
| U6 | 批量收回授权：`acl_ids[]`（批量授予已有） | 改一个 Key 的范围、增删服务所有者 | MCP 网关 |

都要：带上限（如一次 ≤ 500 个）、按调用方的租户过滤、和单条接口同一套判权逻辑（单条接口改成批量接口的特例，不维护两份）。

## 三、MCP 智能体 Key 页的修复

| # | 改什么 |
|---|---|
| 1 | `GET /keys` 服务端分页：limit / offset（或游标）+ total；搜索（已有 `q`）、状态筛选、排序在后端；前端「智能体 Key」「Key 管理」表格改服务端分页 |
| 2 | 一页的授权用 U1 一次取（McpServer、McpTool 各一次，或 U1 支持多个编码一次） |
| 3 | 管理列表不走判权缓存，直接查实时；判权缓存只留给调用链路（`Authorization.access_of`） |
| 4 | **不允许逐个调用**：`_with_grants` 里的逐把 `gather` 删掉；`/keys/me`（单把）也走同一个批量函数 |

## 四、各服务的同类问题（按调用户中心查权限排查）

排查方法：语法树扫描各服务「循环 / 推导式 / gather 里调用户中心客户端及其封装」，再逐个打开核实（排除 `for x in await uc.acl(...)` 这种只调一次的）。

### 读：页面、接口的热路径（先做）

| # | 服务 · 位置 | 现在 | 规模 | 改成 |
|---|---|---|---|---|
| M1 | MCP 网关 `api/admin.py:639` `_with_grants` | 逐把 Key 问两次 accessible（gather） | Key 数 × 2 | 见第三节 |
| M2 | MCP 网关 `access/authorization.py:156` `grants_of` | 服务的「授权」页：逐个工具对象取 acl（gather） | 工具数 | U3 一次 |
| G1 | 模型平台 `api/admin.py:314`（模型列表）、`:377`（市场） | 逐个私有模型取 acl（gather） | 私有模型数 | U3 一次 |
| K1 | 知识库 `access/permission.py:75` `readable` | 智能体每轮检索：逐个绑定的库 check（gather，最多 20 个） | 库数 | U2 一次 |
| K2 | 知识库 `retrieval/service.py:398` `retrieve`、`:502` `get` | 检索 / 看检索记录：逐个库 `load_dataset`（查库 + check，串行） | 库数 × 2 | 一次查库（`IN`）+ U2 一次 |
| K3 | 知识库 `access/usercenter.py:176` `user_names` | 知识集维护人：逐个用户取名字（gather） | 人数 | U5 一次 |
| T1 | TeamFlow `api/mgmt.py:84` `list_teams` | 团队列表：逐个团队 `team_level` → `data_level`（串行，有缓存） | 团队数 | U2 一次；团队列表加分页 |
| T2 | TeamFlow `api/flow.py:128` `list_processes` | 流程列表：逐个锁定版本 `roles` → `resolve`（问用户中心 holders）；逐条流程 `nodes` 查库 | 版本数 + 流程数 | 角色表批量解析；节点一次 `IN` 查；流程列表加分页 |
| T3 | TeamFlow `projects/service.py:380` `readiness` | 逐个绑定的模板：查最新版本 + `resolve` | 模板数 × 2 | 版本一次查；成员（holders）一次取 |
| T4 | TeamFlow `access/control.py:280` | 显示名：缺的用户逐个取（gather，并发 8） | 人数 | U5 一次 |
| T5 | TeamFlow `access/control.py:170` | 授权快照：两个编码的整类级别各问一次（gather） | 2 | U4 一次 |
| A1 | Atlas `auth/service.py:249` `_load_data_levels` | 每人逐个编码问整类级别（Agent、KnowledgeBase，串行） | 2 | U4 一次 |
| O1 | 运营中心 `access.py:226` `resolve` | 每人逐个模块的数据编码问整类级别（gather，12 个模块） | 模块数 | U4 一次 |
| R1 | 报表 `access/usercenter.py:224` `names` | 显示名：逐个用户取 | 人数 | U5 一次 |

### 写：改授权、维护（后做）

| # | 服务 · 位置 | 现在 | 改成 |
|---|---|---|---|
| M3 | MCP 网关 `access/authorization.py:186` `set_scope` | 改一个 Key 在一个服务上的范围：逐个工具 acl + grant / revoke（串行）；`api/admin.py:839` 再按服务逐个调 | U3 取全部工具的 acl，批量授予（已有）+ U6 批量收回 |
| M4 | MCP 网关 `authorization.py:262` `add_owner`、`:269` `remove_owner` | 服务和它的每个工具对象：逐个 acl + grant / revoke | 同上 |
| M5 | MCP 网关 `access/handler.py:51` `tools_removed` | 逐个工具查库 + `drop` + 删库 | 一次查库；用户中心补批量删数据对象 |
| G2 | 模型平台 `keys.py:194` `refresh_many` | 模型授权、可见性变了：逐把 Key 重算有效模型（问用户中心 + 写库，串行） | U1 一次取一批 Key 的主体能用哪些模型，批量写库 |
| A2 | Atlas `auth/backfill.py:46,62` | 回填智能体身份（命令行，一次性）：逐个智能体 acl + grant | 批量写（已有）；逐个查改 U3 |

### 查过、不算问题的

| 看到的 | 为什么不算 |
|---|---|
| 代码仓库 `access/usercenter.py:98`、报表 `access/usercenter.py:102` | 每人只问一次 accessible（编码级 + 逐条数据一次给全），本地过滤 |
| 记忆、技能 | 没有循环调用 |
| 扫到的 `for e in await self._uc.acl(...)`、`{a["id"] for a in await self.grants(...)}` | 被迭代的那一次调用只执行一次 |

### 不是查权限的

全仓库「循环调用外部接口 / 循环操作数据库」的存量排查见 `loop-calls-sweep-20261221.md`（用户中心内部逐行查库、TeamFlow 列表、Atlas 装配、前端每行一个请求等）。

## 五、顺序

1. 用户中心 U1–U6（先 U1、U2、U3，热路径都靠它们）。
2. MCP 网关第三节 + M2；模型平台 G1；知识库 K1–K3；TeamFlow T1–T5；Atlas A1；运营中心 O1；报表 R1。
3. 写路径 M3–M5、G2、A2。
4. 其余循环调用见 `loop-calls-sweep-20261221.md`。
