# 报表平台（report）

把数据建成数据集（一句查询 + 字段的名称 + 指标怎么算 + 谁能看），再用数据集拼看板。每家企业用同一套页面，平台企业多一种数据来源、多看几张视图：

| | 数据视图（SQL） | 自有数据源（SQL） | 监控指标（PromQL） |
|---|---|---|---|
| 看什么 | 费用、用量、失败率这些平台里产生的数 | 企业自己库里的数 | 服务、请求、磁盘这些平台自己的状况 |
| 谁能用来建 | 有「报表配置」、又有视图数据权限的人 | 有「报表配置」的人 | 平台企业里有「平台报表配置」的人 |
| 数从哪来 | 分析库的 `tenant_views`、`platform_views`，只读账号 `view_report` | PostgreSQL、Doris、StarRocks、Prometheus，在「数据源」页面里加 | 平台的 Prometheus |

业务数据不复制进来，每次取数现查；报表平台只发查询，不建表、不改数据。

设计见 [data-views-design.html](../../../agent-platform/doc/design/data-views-design.html)，原理和 C4 图见 [design-report.html](../../../c4-model/report/design-report.html)，界面原型 `agent-platform/doc/prototype/report-platform.html`。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_report` | `report/services/report/` |
| 页面 report-ui | `report/web/`，本机端口见它的 `package.json`。查询编辑器、数据视图两页在 [packages/views-ui](../../../packages/views-ui/README.md)，和监控告警共用 |
| 对话里用的技能「报表看板」 | [report/skill/](../../skill/README.md) |
| SQL 怎么拦、怎么加企业条件 | [infra-platform/libs/dataviews/](../../../infra-platform/libs/dataviews/)，和监控告警共用 |
| 部署 | `deploy/services/report.yaml`，页面在 `deploy/images.yaml` 的 `sites`；网关 `infra-platform/gateway/routes.yaml` |

服务里的几个包：

| 包 | 管什么 |
|---|---|
| `access/` | 谁在用、有哪个角色、私有数据集授权给了谁 |
| `connections/` | 自有数据源：地址检查、密码、连库、同时查几条 |
| `sources/` | 三种来源合成一个读法：给一句查询，拿回列和行 |
| `datasets/` | 数据集：检查查询、字段、指标的写法、公开和私有 |
| `query/` | 一张图取一次数：拼 SQL 或 PromQL、缓存、「今天」是哪天、取不到时怎么说 |
| `dashboards/` | 看板：草稿、排版、发布、复制、收藏、导出 |
| `outline/` | 对话里用名称读写看板 |
| `presets/` | 系统内置的看板 |

## 在本机跑

```bash
make up                                  # PostgreSQL、Redis
uv run python -m atlas_report migrate
uv run python -m atlas_report serve      # http://localhost:8130
```

添加数据源要 KMS 和用户中心在跑。用本机的 PostgreSQL 当数据源时，要把它的地址加进系统参数 `conn.allowed_networks`：默认不许连本机。
没有分析库时「数据视图」是空的，用自有数据源照样能建数据集。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/report.yaml`，照 `config/report.example.yaml` 写；集群里 `deploy/local/config/report.yaml` |
| 系统参数（见下面的「系统参数」） | 本机 `python -m atlas_report params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/report.json` |
| 机密 | `deploy/services/report.yaml` 的 `secrets`：读数据视图的口令在 Secret `atlas-view-readers` 的 `report`，`secrets.sh` 自动生成。自有数据源的密码在页面里填，交 KMS 加密存库 |
| 多一张视图、多一个字段 | [数据平台](../../../dataplatform/services/dataplatform/README.md) 的「把一张加工表开放给人查」，这里不用改 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 一张图取不到数 | 图上写了原因，对应下面「接口」里的取数失败码。这种不算接口报错，日志里没有 `ERROR` |
| `NO_PERMISSION` | 数据集是私有的，这个人没有授权。图上写了找谁；Owner 在数据集页面点「管理授权」，最多半分钟生效 |
| `TIMEOUT` | 数据源自己跑得慢：去那台数据源的慢查询里找；等多久放弃是 `query.default_timeout_s` |
| `BUSY`（排队中） | 同时跑的查询满了：`query.default_concurrency`，按每个数据源算；数据视图按每家企业算 |
| `UNREACHABLE` | 自有数据源：从 Pod 里能不能连上，地址是不是落在不许连的网段。数据视图：分析库连不上，或 `atlas-view-readers` 的口令和数据平台建账号时的不一致，重启数据平台会照着再设一遍 |
| 「数据视图」是空的 | 分析库没装（系统参数 `views.host` 是空的），或者数据平台还没发布：看数据平台日志里的 `publish-views` |
| 看板上写着「数据更新延迟」 | 数据平台今天的批次还没跑完，看运营中心「数据任务」 |
| 数不对 | 先看是不是缓存（`query.cache_ttl_s`），再看数据集的查询和指标的写法；数据视图去看数据平台那天的批次 |
| 费用偏低，图上写着「模型未设置单价」 | 在模型平台给模型填单价，下一批数据起算 |
| 指标算不出来（`METRIC_BROKEN`） | 图上带着原话。字段没了、写法不对、PromQL 执行不了，到数据集里改 |
| 日志里有 `复核没通过` | 有一句改写完的 SQL 没通过发出前的复核，已经拦下，没有发到分析库。**当成安全事件查** |
| 没有「主机与容器」看板 | 它只装在平台企业，由定时任务 `report.presets` 装。看平台企业有没有开通报表平台（运营中心 → 企业 → 应用），系统参数 `prometheus.base_url` 有没有填 |
| 「主机与容器」有几张图是空的 | Prometheus 里有没有数：`kubectl -n atlas-observability port-forward svc/atlas-prometheus 9090`，打开 `/targets` 看采集目标 |

## 接口

经 API 网关 `/report/v1/…`（网关验登录，写 `X-Uid`、`X-Tenant-Id`）：

| 路径 | 内容 |
|---|---|
| `/v1/me` | 当前的人、有没有两个角色、能看几张视图、一个数据集最多几个指标 |
| `/v1/views…`、`/v1/metrics` | 数据视图、字段、前 100 行；平台 Prometheus 里的指标 |
| `/v1/connections…`、`/v1/connection-kinds` | 自有数据源：添加（先测试，通过才保存）、修改、测试、删除、有哪些表和字段。正在用的也能删，用它的数据集不会一起删，会取不到数 |
| `/v1/datasets/run`、`/v1/datasets/measure` | 运行一句查询，看前 100 行；算一遍指标 |
| `/v1/datasets…` | 数据集：新建、修改、公开和私有、删除、看数据 |
| `/v1/query`、`/v1/query/values` | 每张图取一次数，取不到回 200 和原因；一个维度有哪些值 |
| `/v1/dashboards…` | 看板：草稿、排版整份保存、图表、发布、复制、收藏、导出 xlsx |
| `/v1/outlines…` | 用名称、不用编号读写看板，见下面的「在对话里建看板」 |

失败统一 `{code, message, details}`。取数失败不是 HTTP 错误：`{ok: false, failure: {code, message, details}}`，code 有
`NO_PERMISSION`（`details.ask` 是找谁授权）、`FIELD_CHANGED`、`METRIC_DELETED`、`METRIC_BROKEN`、`DATASET_DELETED`、
`CONNECTION_DELETED`、`TIMEOUT`、`UNREACHABLE`、`BUSY`、`BAD_QUERY`、`FAILED`。

**运营接口**（`/ops/v1`，运营中心签名，网关不登记）：租户创建（什么都不用准备）、删除（按表删本租户的数据，
再清 `atlas:report:t:{租户}:*` 的 Redis 键；数据源里的数据不动）、系统参数、系统任务。

## 一次取数怎么走

| 步骤 | 代码 |
|---|---|
| 1. 看这个人能不能看这个数据集。公开的本企业都能看，私有的要有授权；**看图不要求他有视图的权限**，按建的人交出来的范围看 | `access/`、`query/service.py` |
| 2. 数据集的查询当成一张表，外面套上图要的指标、维度、筛选和行数上限 | `query/compiler.py` |
| 3. 数据视图：只许读这个数据集用到的视图，给每张企业视图加上本企业的条件，复核，再发给分析库 | `sources/reader.py` → `atlas_dataviews` |
| 3. 自有数据源（代替上一步）：只许一句 `SELECT`，在只读事务里跑 | `datasets/sql.py`、`connections/` |
| 4. 结果存进缓存：平时最多 `query.cache_ttl_s`，分钟级的视图最多 60 秒，监控指标 15 秒 | `query/cache.py` |

- **「今天」是数据截至的那一刻**，不是现在：看板的「近 7 天」、「本月」、SQL 里的 `CURDATE()` 都按它算。自有数据源和监控指标按真的现在算。
- 数据比平时晚，看板最上面有提示。用到的模型没设单价，图上会写费用按 0 计算。
- 编辑数据集、运行查询按这个人自己的视图权限；没有权限的视图只看得到名称和字段。

## 在对话里建看板

智能平台的对话里，启用了「报表看板」技能的智能体用七个工具找数据、试取数、新建、修改、发布看板。
只用现成的数据集，不能写 SQL；数据源、数据集、指标仍然在页面上建。
方案见 [report-chat-design.html](../../../agent-platform/doc/design/report-chat-design.html)，类图见 [code-outline.html](../../../c4-model/report/code-outline.html)。

| 工具 | 接口（前缀 `/v1/outlines`） | 要什么 |
|---|---|---|
| `report_find` | `GET /search` | 登录就行；只列出看得到的看板、能用的数据集 |
| `report_read_dataset` | `GET /dataset` | 能看这个数据集 |
| `report_try_chart` | `POST /trial` | 同上 |
| `report_read_dashboard` | `GET /dashboard` | 能看这个看板 |
| `report_create_dashboard` | `POST /dashboards` | 能看用到的数据集 |
| `report_update_dashboard` | `PATCH /dashboard` | 看板的负责人，或者有「报表配置」的人 |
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

## 监控指标（PromQL）

| | 写 SQL 的数据集 | 写 PromQL 的数据集 |
|---|---|---|
| 一个指标 | 函数 + 字段的表达式，例如 `SUM(cost)` | 一句 PromQL + 汇总方式（最大、平均、求和）。汇总方式管两件事：几个副本合成一个数，一格时间里的几十个采样合成一个数 |
| 字段 | 查询结果的列 | 结果带的标签，加上采样时间；保存时真的查一次，新标签自动加进来 |
| 时间 | 按日、按月 | 选到分钟；一格多宽按范围自动定，一条线最多 300 个点；图上设的「最多取几行」不管它，几条线用「只看最高的几个」定 |
| 多新 | 见上面「一次取数怎么走」 | 留 15 秒；看板开着每 30 秒自己刷新 |

**系统内置的看板**写在 `presets/`，由定时任务 `report.presets` 装进平台企业，页面上不能改，要改就复制一份；改内置本身就改代码、重新部署。
现在有一张「主机与容器」（`presets/host_container.py`）：告警线和内置告警规则用同一个数。改了它跑 `make alerts-check`，
会用假数据把每张图的 PromQL 真的算一遍。

★ 编码（`code`）定下来就不要改：看板、图、数据集的编号由它算出来，改了就是另一张，收藏和链接都会断。

## 用户中心登记

代码里只用到下面的编码，不往用户中心写应用目录。由运营人员在运营中心「系统 → 应用管理」里录入，编码必须一致。

**应用**

| 编码 | 名称 | 英文名称 | 入口地址 | 说明 |
|---|---|---|---|---|
| `report` | 报表平台 | Reports | `/report-ui/` | 应用范围内的人都能进：看已发布的看板、建自己的草稿看板 |

**操作码与角色**

| 角色 | 操作码 | 能做什么 | 给谁 |
|---|---|---|---|
| 报表配置（Report setup） | `report:manage` | 加自有数据源、建改数据集、改任何人的看板 | 应用的管理员角色，企业的第一个管理员自动得到 |
| 平台报表配置（Platform report setup） | `platform_report:manage` | 上面的全部，加上看平台视图、写 PromQL | 平台企业的运维。角色上勾「只给平台企业」 |

别的企业的人即使拿到平台的操作码也不算数：是不是平台企业看用户中心的标记。

**数据编码**

| 编码 | 名称 | 登记在 | 说明 |
|---|---|---|---|
| `ReportDataset` | 报表数据集（Report datasets） | `report` | 只有**私有**数据集登记成它的数据（数据 id = 数据集 uuid），授只读或 Owner。公开数据集不登记，本企业都能看 |
| `DataView` | 数据视图（Data views） | `dataplatform` | 数据平台登记，「允许查询的应用」里要有 `report`。建数据集要有用到的每张视图的权限 |

★ 数据集改成私有时，本服务把它登记成一条数据，改的人是 Owner；改回公开或删掉时删掉这条数据（授权一起没了）。只有 Owner 能改回公开。
有「报表配置」的人看、改私有数据集也要授权。

## 运营中心、KMS 登记

- 运营中心：系统 `report`，能力 `lifecycle`、`settings`、`jobs`，模块数据编码 `OpsReport`
  （`deploy/local/params/opscenter.json`）；运营密钥是 Secret `atlas-ops-keys` 的 `report`（`secrets.sh` 建）。
- KMS：密钥 `report.connection-password`，调用方 `report`（加密、解密、换新），写在 `deploy/local/kms-keys.json`。

## 系统参数（运营中心「系统 → 系统参数」里改，每次用时读）

| 键 | 默认 | 说明 |
|---|---|---|
| `query.row_limit` | 5000 | 一张图最多取多少行 |
| `query.default_timeout_s` | 30 | 自有数据源没单独设时的查询超时，也是单独设的上限；数据视图用它 |
| `query.default_concurrency` | 8 | 自有数据源没单独设时同时查询几条，也是上限；数据视图每家企业同时几条 |
| `query.cache_ttl_s` | 300 | 取数结果缓存多久；用到分钟级视图的最多 60 秒 |
| `query.slot_wait_s` | 3 | 同时查询满了等多久，等不到回「排队中」 |
| `conn.denied_networks` | 本机、链路本地 | 数据源地址还不能落在这些网段 |
| `conn.allowed_networks` | 空 | 例外：落在拒绝网段里、但可以作为数据源的地址（如集群里专门放的演示库） |
| `views.host`、`views.port`、`views.account` | 空、9030、`view_report` | 分析库的地址和只读账号。地址留空就是没有分析库 |
| `prometheus.base_url` | 空 | 平台的 Prometheus。留空就不能写 PromQL，也不装内置看板 |
| `dashboard.timezone` | `Asia/Shanghai` | 「今天」「本月」按哪个时区算 |
| `web.base_url` | 空 | 报表平台页面的地址，对话里给用户的链接用它拼；空的就不给链接。首次部署写成 `<平台地址>/report-ui` |

★ 平台自己的网段（集群 Pod / Service 网段、各节点和宿主地址）由部署写进启动配置
`platform_networks`（`deploy/local/apply.sh` 从集群探测，`PLATFORM_CIDRS="a,b"` 可手动指定），
一律拒绝，不用写进 `conn.denied_networks`。探测不到的（同一 VPC 里别的平台主机、宿主机的 docker0 网桥）
仍要加进 `conn.denied_networks`。地址检查在共享库 `atlas_netguard`（MCP 网关、模型平台、Atlas 也用它）。

## 系统任务

`report.presets`（安装内置看板）：每 5 分钟看一次，装好就不再做；平台企业还没开通报表平台就接着等。`prometheus.base_url` 留空时没有这个任务。

## 从旧版本升级

旧版本的数据集是「选一张表」，平台里的数由数据平台给每家企业登记一条连接。按顺序做：

1. 用户中心先升级（要有「只给平台企业」和「允许查询的应用」），照上面录入操作码、角色和数据编码；再升级数据平台，等「数据视图」发布出来；最后升级本服务和页面。
2. 建表迁移 `r0005` 把旧数据集换成等价的 SQL：平台登记的换成数据视图，自己的库写成 `SELECT … FROM` 原来那张表。编号、字段、指标都不变，看板不用重做。
3. 以前由 `presets` 命令装的看板，现在由定时任务接着管，部署脚本不再调命令。
4. 以前平台登记连接用的 Secret `atlas-report-providers` 不用了，可以删；旧列留一个版本，下一版去掉。

回退到旧版本：先删掉新版本里建的数据集，旧代码没有它们要的表名。迁移文件开头写了细节。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-report -- …`）

```bash
python -m atlas_report migrate       # Pod 的 initContainer 也会跑
python -m atlas_report params list
```

## 测试

```bash
uv run pytest -q report/services/report/tests
```

都是单元测试。自有数据源是 `tests/fake_dw.py`，Prometheus 是 `tests/fake_prom.py`，数据视图是 `infra-platform/testing/` 的 `view_lake`，
证明不了：查询在真的 StarRocks 上快不快、账号的权限和资源组是不是真的生效。
页面上新建数据集时带出来的查询，由 `scripts/tests/test_data_views.py` 拿真的视图定义查一遍。
