# 报表平台（report）

企业添加自己的数据源（PostgreSQL、Doris、StarRocks、Prometheus），或者用平台登记好的「平台数据」，把一张表（指标库是几句 PromQL）建成数据集（字段含义 + 指标口径 + 谁能看），再用数据集拼看板。
数据源里的业务数据不复制进来，每次取数现查；报表平台只读：只发查询，不建表、不改数据。
设计、原理、C4 图见 `c4-model/report/design-report.html`；界面原型 `agent-platform/doc/prototype/report.html`，菜单和列表页以 `agent-platform/doc/prototype/ops-console.html` 为准。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_report`（领域：access / connections / datasets / query / dashboards / outline / ops，系统预置的看板 presets/，入口 api/） | `report/services/report/` |
| 界面 report-ui（Next.js，basePath `/report-ui`） | `report/web/` |
| 智能体技能「报表看板」 | [report/skill/](../../skill/README.md) |
| 部署 | `deploy/services/report.yaml`、页面在 `deploy/images.yaml` 的 `sites`；网关 `infra-platform/gateway/routes.yaml` |

## 在本机跑

```bash
make up                                  # PostgreSQL、Redis
uv run python -m atlas_report migrate
uv run python -m atlas_report serve      # http://localhost:8130
```

添加数据源要 KMS 和用户中心在跑。用本机的 PostgreSQL 当数据源时，要把它的地址加进系统参数 `conn.allowed_networks`：默认不许连本机。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/report.yaml`，照 `config/report.example.yaml` 写；集群里 `deploy/local/config/report.yaml` |
| 系统参数（见下面的「系统参数」） | 本机 `python -m atlas_report params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/report.json` |
| 机密 | 数据库、Redis 的账号，给平台系统登记连接用的签名密钥：`deploy/services/report.yaml` 的 `secrets`。数据源的密码在页面里填，交 KMS 加密存库 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 一张图取不到数 | 图上写了原因，对应下面「接口」里的取数失败码。这种不算接口报错，日志里没有 `ERROR` |
| `TIMEOUT` | 数据源自己跑得慢：去那台数据源的慢查询里找；等多久放弃是 `query.default_timeout_s` |
| `BUSY`（排队中） | 这个数据源同时查询的数满了：`query.default_concurrency`，或数据源自己单独设的 |
| `CONNECTION_UNREACHABLE` | 从 Pod 里能不能连上数据源；地址是不是落在不许连的网段 |
| 数不对 | 先看是不是缓存（`query.cache_ttl_s`），再看指标的口径；平台数据去看数据平台那天的批次 |
| 指标算不出来（`METRIC_BROKEN`） | PromQL 执行不了，图上带着 Prometheus 的原话；到数据集里改这个指标 |
| 没有「主机与容器」看板 | 它只装在平台企业。先看平台企业有没有开通报表平台（运营中心 → 企业 → 应用），再跑下面的 `presets`，输出写着装了没有、为什么 |
| 「主机与容器」有几张图是空的 | 指标库里有没有数：`kubectl -n atlas-observability port-forward svc/atlas-prometheus 9090`，打开 `/targets` 看采集目标 |
| 提示字段变了 | 数据源的表结构改了，由 `report.schema_check` 发现：到数据集里处理 |

## 接口

经 API 网关 `/report/v1/…`（网关验登录，写 `X-Uid`、`X-Tenant-Id`）。各文件顶部有完整列表：

| 文件 | 内容 |
|---|---|
| `api/connections.py` | 数据源：类型、添加（先测试，通过才保存）、修改、测试、删除、表和字段；指标库试一句 PromQL（只有报表管理员） |
| `api/datasets.py` | 数据集：从表建、从 PromQL 建、字段设置、指标、公开 / 私有、表结构核对、删字段前看影响面、使用情况 |
| `api/query.py` | 取数：`POST /v1/query`（每张图一次，取不到数回 200 和原因）、指标试算、维度取值、数据集预览 |
| `api/dashboards.py` | 看板：草稿、排版整份保存、图表、发布、复制、收藏、导出 xlsx |
| `api/me.py` | 当前的人、是不是报表管理员 |
| `api/outline.py` | 用名称、不用编号读写看板，给 MCP 网关登记成工具，见下面的「在对话里建看板」 |

失败统一 `{code, message, details}`。取数失败不是 HTTP 错误：`{ok: false, failure: {code, message}}`，code 有
`NO_PERMISSION`（`details.ask` 是能找谁申请）、`FIELD_CHANGED`、`METRIC_DELETED`、`METRIC_BROKEN`、
`DATASET_DELETED`、`CONNECTION_DELETED`、`CONNECTION_REVOKED`（平台停用了它提供的连接）、`TIMEOUT`、`UNREACHABLE`、`BUSY`、`BAD_QUERY`。

**平台提供的连接**（`/ops/v1/tenants/{企业}/provided-connections`，`api/provided.py`，网关不登记）：平台里别的系统替企业登记的数据源，现在只有
数据平台。每个提供方一把签名密钥（机密 `provider_keys`，JSON `{编码: 密钥}`），只能动自己名下的。企业能用
它建数据集，不能改、不能删，也看不到地址和账号；地址不经「不许连平台网段」的检查，因为它不是企业填的。
名称和说明是中文，其他语言的放在 `translations`（`{"en-US": {"name": …, "description": …}}`），没给的显示中文。

**运营接口**（`/ops/v1`，运营中心签名，网关不登记）：租户创建（什么都不用准备）、删除（按表删本租户的数据，
再清 `atlas:report:t:{租户}:*` 的 Redis 键；数据源本身一样不动）、系统参数、系统任务。

## 在对话里建看板

智能平台的对话里，启用了「报表看板」技能的智能体用七个工具找数据、试取数、新建、修改、发布看板。
只用现成的数据集；数据源、数据集、指标仍然在页面上建。
方案见 [report-chat-design.html](../../../agent-platform/doc/design/report-chat-design.html)，类图见 [code-outline.html](../../../c4-model/report/code-outline.html)。

| 工具 | 接口（前缀 `/v1/outlines`） | 要什么 |
|---|---|---|
| `report_find` | `GET /search` | 登录就行；只列出看得到的看板、能用的数据集 |
| `report_read_dataset` | `GET /dataset` | 能看这个数据集 |
| `report_try_chart` | `POST /trial` | 同上 |
| `report_read_dashboard` | `GET /dashboard` | 能看这个看板 |
| `report_create_dashboard` | `POST /dashboards` | 能看用到的数据集 |
| `report_update_dashboard` | `PATCH /dashboard` | 看板的负责人，或者报表管理员 |
| `report_publish_dashboard` | `POST /dashboard/publish` | 同上 |

- 代码在 `outline/`：只管名称和编号互换、图形配不配、存好以后取一次数。存、发布、取数、权限都调页面用的那一套。
- 登记：`deploy/server/mcp-report-dashboards.yaml`，平台服务名 `report-dashboards`；装了报表平台的环境由 `deploy/server/mcp-cutover.sh` 一起登记。
- 技能要发布到技能市场，步骤见 [report/skill/README.md](../../skill/README.md)。启用技能就带上这组工具，对应关系是 Agent 服务的系统参数 `skill.platform_services`。
- 只接以人为权限的调用（`X-Auth-Uid` 就是 `X-Uid`），数字员工调了返回 `PEOPLE_ONLY`。
- 改和发布都要带读到的 `rev`。看板被别人改过，不保存、不发布，返回最新内容。
- 已发布的看板改了大家马上看到，所以要写 `change_published`，没写就不保存。
- 存好以后每张图取一次数，4 张同时取，最多等 20 秒。没等到的写明「没取到」，看板照样存好；那条查询不会取消，跑完进缓存。
- 同一个人同时建两次一样的看板，只会有一个：建之前在库里按「人 + 看板名称」加锁（`db/locks.py`）。
- 改了接口的参数，登记文件和技能要一起改，`tests/test_outline_tools.py` 会比。

## 指标库（Prometheus）

| | 从表建的 | 从 PromQL 建的 |
|---|---|---|
| 一个指标 | 函数 + 字段的表达式 | 一句 PromQL + 汇总方式（最大、平均、求和）。汇总方式管两件事：几个副本合成一个数，一格时间里的几十个采样合成一个数 |
| 字段 | 库里的列 | 结果带的标签，加上采样时间；保存指标时真的查一次，新标签自动加进来 |
| 时间 | 按日、按月 | 选到分钟；一格多宽按范围自动定，一条线最多 300 个点；图上设的「最多取几行」不管它，几条线用「只看最高的几个」定 |
| 多新 | 结果留 5 分钟 | 留 15 秒；看板开着每 30 秒自己刷新 |

**系统预置的看板**写在 `presets/`，由 `presets` 命令装进平台企业，页面上不能改，要改就复制一份；改预置本身就改代码、重新部署。
现在有一张「主机与容器」（`presets/host_container.py`）：告警线和基础告警用同一个数。改了它跑 `make alerts-check`，
会用假数据把每张图的 PromQL 真的算一遍。

★ 编码（`code`）定下来就不要改：看板、图、数据集的编号由它算出来，改了就是另一张，收藏和链接都会断。

## 用户中心登记

代码里只用到下面的编码，不往用户中心写应用目录。由运营人员在运营中心「系统 → 应用管理」里录入，编码必须一致。

**应用**

| 编码 | 名称 | 英文名称 | 入口地址 | 说明 |
|---|---|---|---|---|
| `report` | 报表平台 | Reports | `/report-ui/` | 应用范围内的人都能进：看已发布的看板、建自己的草稿看板 |

**操作码与角色**

| 操作码 | 英文名称 | 角色（建议） | 能做什么 |
|---|---|---|---|
| `report:manage` | Manage data sources, datasets, metrics, and dashboards（模块 Reports） | 报表管理员 | 添加数据源、建改数据集和指标、改任何人的看板 |

**数据编码**

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `ReportDataset` | 报表数据集 | Report datasets | 只有**私有**数据集登记成它的数据（数据 id = 数据集 uuid），按单个数据集或「全部」授只读。公开数据集不登记，人人能看 |

★ 数据集改成私有时，本服务把它登记成一条数据、操作的人是 Owner；改回公开或删掉时删掉这条数据（授权一起没了）。
报表管理员看私有数据集的数据也要授权：能改和能看是两回事。

## 运营中心、KMS 登记

- 运营中心：系统 `report`，能力 `lifecycle`、`settings`、`jobs`，模块数据编码 `OpsReport`
  （`deploy/local/params/opscenter.json`）；运营密钥是 Secret `atlas-ops-keys` 的 `report`（`secrets.sh` 建）。
- KMS：密钥 `report.connection-password`，调用方 `report`（加密、解密、换新），写在 `deploy/local/kms-keys.json`。

## 系统参数（运营中心「系统 → 系统参数」里改，每次用时读）

| 键 | 默认 | 说明 |
|---|---|---|
| `query.row_limit` | 5000 | 一张图最多取多少行 |
| `query.default_timeout_s` | 30 | 数据源没单独设时的查询超时；也是单独设的上限 |
| `query.default_concurrency` | 8 | 数据源没单独设时同时查询几条；也是上限 |
| `query.cache_ttl_s` | 300 | 取数结果缓存多久 |
| `query.slot_wait_s` | 3 | 同时查询满了等多久，等不到回「排队中」 |
| `conn.denied_networks` | 本机、链路本地 | 数据源地址还不能落在这些网段 |
| `conn.allowed_networks` | 空 | 例外：落在拒绝网段里、但可以作为数据源的地址（如集群里专门放的演示库） |
| `web.base_url` | 空 | 报表平台页面的地址，对话里给用户的链接用它拼；空的就不给链接。首次部署写成 `<平台地址>/report-ui` |
| `schema_check.due_minutes` | 60 | 一个数据集多久核对一次表结构 |

★ 平台自己的网段（集群 Pod / Service 网段、各节点和宿主地址）由部署写进启动配置
`platform_networks`（`deploy/local/apply.sh` 从集群探测，`PLATFORM_CIDRS="a,b"` 可手动指定），
一律拒绝，不用写进 `conn.denied_networks`。探测不到的（同一 VPC 里别的平台主机、宿主机的 docker0 网桥）
仍要加进 `conn.denied_networks`。地址检查在共享库 `atlas_netguard`（MCP 网关、模型平台、Atlas 也用它）。

## 系统任务

`report.schema_check`（数据集表结构核对）：每个实例每 10 分钟跑一轮，按数据集抢（`SKIP LOCKED`），到期的才核对；
发现缺字段、新列记在数据集上，界面提示管理员处理。报表管理员打开数据集时也会核对一次。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-report -- …`）

```bash
python -m atlas_report migrate   # Pod 的 initContainer 也会跑
# 把系统预置的看板装进平台企业；可以重复跑。ATLAS_ALERTING=on 时 apply.sh 会跑它
python -m atlas_report presets --prometheus http://atlas-prometheus.atlas-observability:9090
```

## 测试

```bash
uv run pytest -q report/services/report/tests   # 数据源是 tests/fake_dw.py，指标库是 tests/fake_prom.py
```
