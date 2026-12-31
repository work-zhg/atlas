# 数据平台（dataplatform）

每天凌晨把各业务系统前一天的数据搬进分析库 StarRocks，加工成主题表，发布成**各企业共用的数据视图**；报表平台、监控告警各用一个只读账号直接从分析库读，查的时候由查询组件
`atlas_dataviews` 加上企业条件。写明要勤更新的视图，当天的数据每 5 分钟再更新一次。只有平台方用，企业看不到它。

方案见 `agent-platform/doc/design/data-platform-design.html`，数据视图见 `data-views-design.html`，C4 图见 `c4-model/dataplatform/design-dataplatform.html`。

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
| 机密 | 数据库账号、报表平台和监控告警两个只读账号的密码（Secret `atlas-view-readers`，`secrets.sh` 建）：`deploy/services/dataplatform.yaml` 的 `secrets`。业务库、分析库的密码交 KMS 加密存库 |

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
| 当天的数不动了 | 运营中心「数据任务」顶上写着停在几点；类型选「当天更新」看最近一批停在哪个任务。系统参数 `schedule.live_every_s` 是 0 就是关掉了 |
| 任务都在排队 | 执行器在不在：`kubectl -n atlas-system get pods -l app=atlas-dataplatform-worker` |
| 企业看不到数据视图，或「没有权限」 | 表 `dp_view_registration` 里这家企业的行：`waiting` 是还没登记到用户中心，`error` 写着原因，每 5 分钟再试。用户中心里没登记应用 `dataplatform` 或数据编码 `DataView` 也会这样 |
| 新加的视图选不到 | 定时任务 `dataplatform.publish-views` 的日志；没通过检查的视图服务起不来，线上还是上一版 |
| 报表、告警连不上分析库 | 定时任务 `dataplatform.warehouse-settings` 建两个只读账号；三边的密码是同一个 Secret `atlas-view-readers` |

## 一天的数据怎么走

以「每个人花了多少模型费用」为例，每天 02:00（北京时间）开前一天的批次：

| 步骤 | 谁做 | 结果 |
|---|---|---|
| 1. 搬 | 执行器给每张导出视图起一个同步 Pod，跑完就删 | 原始库 `ods.ods_model_call` 等，一天一块 |
| 2. 加工 | 执行器给 StarRocks 发 SQL，数据不出分析库 | 加工库 `dw`：维度 `dim_*` → 明细 `dwd_*` → 汇总 `dws_*` |
| 3. 检查 | 行数和业务库对得上、主键不重复、汇总和明细对得上 | 不过就不换，报表看到的还是上一版 |
| 4. 换上 | 临时块和正式块整块对调，一瞬间的事 | 重跑、补数多少次，结果都一样 |
| 5. 开放给人查 | 视图只挑字段，不搬数据。旁边放着视图目录 `view_catalog` 和数据更新情况 `data_freshness` | 企业视图在 `tenant_views`，平台视图在 `platform_views` |

任务之间的先后不用配：加工 SQL 里读了哪张表，就等哪张表。

## 当天的数据怎么走

视图写了 `every: minutes` 的表，和它要读的那些表，每 5 分钟开一批「当天更新」，走的还是上面几步，不同的是：

| | 每天凌晨那批 | 当天更新 |
|---|---|---|
| 哪些表 | 全部 | 写明要勤更新的和它们的上游 |
| 哪天 | 前一天 | 今天；凌晨那批还没做完时，前一天也一起更新 |
| 小表 | 一律重搬 | 先比一眼业务库的指纹（行数和内容），没变就不搬，沿用上一版 |
| 失败了 | 重试，还不行就告警 | 不重试，5 分钟后下一批自然会再做；停住超过 10 分钟才告警 |
| 算不算对过账 | 算 | 不算；`data_freshness` 里 `reconciled` 是假 |

- 一批没做完，不开下一批；凌晨那批开始时，同一天没跑的「当天更新」让路。
- `data_freshness` 的 `data_until` 是这批开始的时刻：告警和报表把 SQL 里的「现在」「今天」换成它再查，所以不会把还没搬完的几分钟算成 0。
- 「当天更新」的批次留 3 天就删，不能重跑。要改历史日期用补数。

## 加一张表

**业务系统给一张新表**：在它的 `exports.py` 里加一个 `ExportView`。随服务迁移建视图，下一个批次自动建表、开始同步，数据
平台不用改。

**加一张加工表**：在 `src/atlas_dataplatform/topics/<主题>/` 里加一个 `.sql`，文件头写表名、说明、主键、每列的类型和含义，
下面是 `SELECT`。规矩（不合规服务起不来）：

- 每个 `JOIN` 的条件里都要带 `tenant_uuid`，不然会把别家的行连进来；
- 只读一天的数据：`WHERE biz_date = :biz_date`；
- 每列写「名称 | 类型 | 中文说明（单位） | 英文说明 (unit)」；不开放给人查的表可以不写英文。

**把一张加工表开放给人查**：在文件头写 `view:`，随版本发布，企业的告警和报表里就能选到，那两边不用改：

```yaml
view:
  kind: tenant        # tenant 企业视图，platform 平台视图
  every: day          # 多久更新一次：day 是每天凌晨，minutes 是当天的数据每 5 分钟更新，不写是 day
  about: 每天按模型、部门、人员、智能体合计 | Daily totals by model, department, person, and agent
```

- 企业视图必须有 `tenant_uuid` 列；平台视图不能有人员、部门、智能体、会话这几类列。字段的中英文没写全也发布不出去。
- 视图和目录由定时任务 `dataplatform.publish-views` 换上，内容没变就不动。目录的格式定在 `infra-platform/libs/dataviews`。
- 新视图会登记到用户中心，给每家企业各一条，Owner 是超级管理员；平台视图只登记给平台企业。没登记上的每 5 分钟再试。
- 平台视图的 `totals` 里写 `by: tenant_uuid`，换上之前逐家和企业视图核对，差一分都不换。
- 数据到点没更新，由主题的 `deadline` 判断，通知平台运维；企业的规则这时不算，不会误发恢复。

**口径改了**：改 SQL 发版，然后在运营中心「数据任务」点「补数」，选要重算的日期。

## 接口

只有运营接口 `/ops/v1`（运营中心签名），不经 API 网关：

| 路径 | 内容 |
|---|---|
| `/tenants/{企业}` | 开通：把每张企业视图登记到用户中心，分析库里什么都不用建。关闭：把它的合计并进「已关闭的企业」，再分批清它的行 |
| `/pipeline/…` | 批次、运行、重跑、补数、表、业务库、告警（`api/pipeline.py`） |
| `/settings`、`/jobs` | 系统参数、系统任务 |

## 登记

- 运营中心：系统 `dataplatform`，能力 `lifecycle`、`settings`、`jobs`、`data_pipeline`，模块数据编码 `OpsDataPlatform`。
  它是**可选**系统：地址（系统参数 `systems.dataplatform.base_url`）留空就当没部署，开通企业时跳过。
- 用户中心（运营中心「系统 → 应用管理」）：应用 `dataplatform`（数据平台，Data Platform，不进菜单），数据编码 `DataView`
  （数据视图，Data views），允许 `monitoring`、`report` 两个应用来查。视图由本服务登记，已有的企业、新开的企业都会自动补上。
- KMS：密钥 `dataplatform.account-password`，调用方 `dataplatform`（`deploy/local/kms-keys.json`）。

## 系统参数

`python -m atlas_dataplatform params list` 列出全部。常改的：

| 键 | 默认 | 说明 |
|---|---|---|
| `schedule.open_at` | 02:00 | 每天几点开前一天的批次 |
| `schedule.live_every_s` | 300 | 当天的数据隔几秒更新一批。0 = 关掉，只有每天凌晨那批 |
| `worker.slots` | 4 | 一个执行器同时带几条任务 |
| `worker.stall_after_s` | 1800 | 多久没有新写入的行就判为卡住、停掉重来。行数还在涨就不停 |
| `sync.memory_mb` | 1024 | 一个同步 Pod 的内存 |
| `warehouse.report_cores` | 0 | 每个计算节点给报表留几个专用的核。0 = 不专用，按权重分；8 核以上的机器建议留一半 |
| `warehouse.pipeline_cpu_percent` | 25 | 没有专用的核时，加工的算力权重是报表的百分之几 |
| `warehouse.alert_cpu_percent` | 10 | 没有专用的核时，告警查询的算力权重是报表的百分之几 |
| `warehouse.report_query_mem_mb` | 1024 | 一条报表、告警查询最多用多少内存，超了只停这一条 |
| `views.report_connections` | 100 | 报表平台的只读账号最多几个连接 |
| `views.alert_connections` | 40 | 监控告警的只读账号最多几个连接 |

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
