# 数据平台（dataplatform）

每天凌晨把各业务系统前一天的数据搬进分析库 StarRocks，加工成主题表，发布到**每个企业自己的发布库**；报表平台用平台
登记好的只读连接读，监控告警用另一个只读账号读。只有平台方用，企业看不到它。

方案见 `agent-platform/doc/design/data-platform-design.html`，C4 图见 `c4-model/dataplatform/design-dataplatform.html`。

| 部分 | 位置 |
|---|---|
| 服务与执行器 `atlas_dataplatform`（同一个包，`serve` / `worker` 两个进程） | `dataplatform/services/dataplatform/` |
| 业务系统交数据的约定（导出视图、清单）`atlas_dataexport` | `infra-platform/libs/dataexport/` |
| 各业务系统的导出声明 | 各服务包里的 `exports.py`（模型网关、用户中心、Agent 服务） |
| 同步镜像（精简的 SeaTunnel） | `docker/seatunnel/` |
| 页面 | 运营中心「数据平台 → 数据任务」（`/dataplatform-ops-ui`）：`dataplatform/ops-web/` |
| 部署 | `deploy/services/dataplatform.yaml`，页面在 `deploy/images.yaml` 的 `sites`；分析库 `deploy/local/60-starrocks.yaml`、`warehouse.sh`；`.env` 写 `ATLAS_DATAPLATFORM=on` 才装 |

## 在本机跑

```bash
make up                                        # PostgreSQL
uv run python -m atlas_dataplatform migrate
uv run python -m atlas_dataplatform serve      # http://localhost:8140
uv run python -m atlas_dataplatform worker     # 另开一个终端：执行器
```

这样只能看接口。真的跑一天的数据要 StarRocks 和 K8s（同步任务是 Pod）：`.env` 写 `ATLAS_DATAPLATFORM=on`，再跑 `deploy/local/apply.sh`。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/dataplatform.yaml`，照 `config/dataplatform.example.yaml` 写；集群里 `deploy/local/config/dataplatform.yaml` |
| 系统参数（见下面的「系统参数」） | 本机 `python -m atlas_dataplatform params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/dataplatform.json` |
| 机密 | 数据库账号、往报表平台登记连接、往监控告警登记账号的签名密钥：`deploy/services/dataplatform.yaml` 的 `secrets`。业务库、分析库的密码交 KMS 加密存库 |

业务库的地址和只读账号用 `sources register` 登记，`warehouse.sh init` 会做。

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 报表里没有昨天的数据 | 运营中心「数据任务」：昨天的批次有没有、停在哪个任务 |
| 批次没开 | 定时任务 `dataplatform.schedule`；系统参数 `schedule.open_at` |
| 任务失败 | 任务详情里有原因和同步 Pod 的日志。修好以后点「重跑」，跑多少次结果都一样 |
| 任务被判「卡住」停掉 | 一直没有新写入的行。业务库慢就把 `worker.stall_after_s` 调大 |
| 检查没通过 | 详情里写了是哪条；这时报表看到的还是上一版，数不会错，只是旧 |
| 任务都在排队 | 执行器在不在：`kubectl -n atlas-system get pods -l app=atlas-dataplatform-worker` |
| 新开的企业没有平台数据 | 运营中心「企业列表」的「…」里点「补建系统数据」，选数据平台；`REPORT_REFUSED` 是报表平台不接受登记，看两边的签名密钥 |
| 企业的「业务告警」显示未接入分析库 | 本服务日志里的「告警账号没登记好」。监控告警连不上不影响开通企业，每 5 分钟自动再登记一次；`MONITORING_REFUSED` 看两边的签名密钥 |

## 一天的数据怎么走

以「每个人花了多少模型费用」为例，每天 02:00（北京时间）开前一天的批次：

| 步骤 | 谁做 | 结果 |
|---|---|---|
| 1. 搬 | 执行器给每张导出视图起一个同步 Pod，跑完就删 | 原始库 `ods.ods_model_call` 等，一天一块 |
| 2. 加工 | 执行器给 StarRocks 发 SQL，数据不出分析库 | 加工库 `dw`：维度 `dim_*` → 明细 `dwd_*` → 汇总 `dws_*` |
| 3. 检查 | 行数和业务库对得上、主键不重复、汇总和明细对得上 | 不过就不换，报表看到的还是上一版 |
| 4. 换上 | 临时块和正式块整块对调，一瞬间的事 | 重跑、补数多少次，结果都一样 |
| 5. 企业看到 | 每个企业一个库，里面只有视图，企业编号写死在视图里 | `mart_<企业编号>`，报表平台、监控告警各用一个只读账号连 |

任务之间的先后不用配：加工 SQL 里读了哪张表，就等哪张表。

## 加一张表

**业务系统给一张新表**：在它的 `exports.py` 里加一个 `ExportView`。随服务迁移建视图，下一个批次自动建表、开始同步，数据
平台不用改。

**加一张加工表**：在 `src/atlas_dataplatform/topics/<主题>/` 里加一个 `.sql`，文件头写表名、说明、主键、每列的类型和含义，
下面是 `SELECT`。规矩（不合规服务起不来）：

- 每个 `JOIN` 的条件里都要带 `tenant_uuid`，不然会把别家的行连进来；
- 只读一天的数据：`WHERE biz_date = :biz_date`；
- `publish: true` 的才会给企业看，它必须有 `tenant_uuid` 列。

**让一列可以用来告警**：在发布表（`publish: true`）的文件头写 `alerts:`，企业就能在「业务告警」里选到它，监控告警不用改：

```yaml
alerts:
  metrics:
    model_cost: {category: cost, add: [cost], digits: 2}
    model_failures: {category: calls, add: [call_count], subtract: [success_count], per: [call_count], times: 100, digits: 1}
  dimensions:
    dept: {id: dept_uuid, name: dept_name}
```

- 数 =（`add` 几列之和 − `subtract` 几列之和）÷ `per` 几列之和 × `times`；这些列先在时间范围里求和，再相除。
- `category` 是类别，对应用户中心的操作 `<类别>_alert:view`、`:manage`。加一个新类别，要先在用户中心录入这两个操作。
- `gap` 找出「有发生、数却是 0」的对象提醒用户，例如没填单价的模型。
- 指标、类别、维度的中英文名称和单位写在 `outlet/alerting.py` 和词条里。
- 数据到点没更新，由主题的 `deadline` 判断，通知平台运维；企业的规则这时不算，不会误发恢复。

**口径改了**：改 SQL 发版，然后在运营中心「数据任务」点「补数」，选要重算的日期。

## 接口

只有运营接口 `/ops/v1`（运营中心签名），不经 API 网关：

| 路径 | 内容 |
|---|---|
| `/tenants/{企业}` | 开通：建发布库、视图、两个只读账号，登记到报表平台、监控告警。关闭：先撤连接、删账号和库，再分批清它的行 |
| `/pipeline/…` | 批次、运行、重跑、补数、表、业务库、告警（`api/pipeline.py`） |
| `/settings`、`/jobs` | 系统参数、系统任务 |

## 登记

- 运营中心：系统 `dataplatform`，能力 `lifecycle`、`settings`、`jobs`、`data_pipeline`，模块数据编码 `OpsDataPlatform`。
  它是**可选**系统：地址（系统参数 `systems.dataplatform.base_url`）留空就当没部署，开通企业时跳过。
- 已有的企业：第一次装上之后，在运营中心「企业列表」右上角的「…」里点「补建系统数据」，选数据平台，给每个企业开发布库。
- KMS：密钥 `dataplatform.account-password`，调用方 `dataplatform`（`deploy/local/kms-keys.json`）。
- 报表平台：提供方编码 `dataplatform`，签名密钥在 Secret `atlas-report-providers`（`apply.sh` 建，两边同一把）。
- 监控告警：来源编码 `dataplatform`，签名密钥在 Secret `atlas-alert-providers`（`secrets.sh` 建，两边同一把）。系统参数
  `monitoring.base_url` 留空就当没装监控告警：不建告警账号，不推指标目录。指标目录每 5 分钟推一次，重复推没有影响。

## 系统参数

`python -m atlas_dataplatform params list` 列出全部。常改的：

| 键 | 默认 | 说明 |
|---|---|---|
| `schedule.open_at` | 02:00 | 每天几点开前一天的批次 |
| `worker.slots` | 4 | 一个执行器同时带几条任务 |
| `worker.stall_after_s` | 1800 | 多久没有新写入的行就判为卡住、停掉重来。行数还在涨就不停 |
| `sync.memory_mb` | 1024 | 一个同步 Pod 的内存 |
| `warehouse.report_cores` | 0 | 每个计算节点给报表留几个专用的核。0 = 不专用，按权重分；8 核以上的机器建议留一半 |
| `warehouse.pipeline_cpu_percent` | 25 | 没有专用的核时，加工的算力权重是报表的百分之几 |
| `warehouse.alert_cpu_percent` | 10 | 没有专用的核时，业务告警查询的算力权重是报表的百分之几 |
| `warehouse.report_query_mem_mb` | 1024 | 一条报表、告警查询最多用多少内存，超了只停这一条 |
| `outlet.alert_max_connections` | 5 | 每家企业的告警账号最多几个连接 |

## 运维命令（`kubectl -n atlas-system exec -i deploy/atlas-dataplatform -- …`）

```bash
python -m atlas_dataplatform migrate                 # Pod 的 initContainer 也会跑
python -m atlas_dataplatform bootstrap --compute-node <主机名>:9050   # root 密码从标准输入读
python -m atlas_dataplatform bootstrap --rotate      # 换一遍三个平台账号的密码，换完重启服务和执行器
python -m atlas_dataplatform sources list
python -m atlas_dataplatform sources register        # 业务库的地址和只读账号，从标准输入读 JSON
```

平时不用手动跑：`deploy/local/warehouse.sh init` 会按顺序做完，能重复跑。

## 测试

```bash
uv run pytest -q dataplatform/services/dataplatform/tests
```

都是单元测试，不用起 PostgreSQL、StarRocks、SeaTunnel：

- 元数据库、业务库是内存里的（`infra-platform/testing/`、`tests/business.py`）。
- 转换 SQL 由 sqlglot 在内存里真的算一遍（`tests/compute.py`）；发给 StarRocks 的其他语句、给 SeaTunnel 的配置只核对内容。
- 语句在真的 StarRocks 上能不能执行、同步镜像能不能跑，测不到，上线前在测试环境里看。
