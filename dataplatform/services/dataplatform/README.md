# 数据平台（dataplatform）

每天凌晨把各业务系统前一天的数据搬进分析库 StarRocks，加工成主题表，发布到**每个企业自己的发布库**；报表平台用平台
登记好的只读连接读。只有平台方用，企业看不到它。

方案见 `agent-platform/doc/design/data-platform-design.html`，C4 图见 `c4-model/dataplatform/design-dataplatform.html`。

| 部分 | 位置 |
|---|---|
| 服务与执行器 `atlas_dataplatform`（同一个包，`serve` / `worker` 两个进程） | `dataplatform/services/dataplatform/` |
| 业务系统交数据的约定（导出视图、清单）`atlas_dataexport` | `infra-platform/libs/dataexport/` |
| 各业务系统的导出声明 | 各服务包里的 `exports.py`（模型网关、用户中心、Agent 服务） |
| 同步镜像（精简的 SeaTunnel） | `docker/seatunnel/` |
| 页面 | 数据平台运营 `/dataplatform-ops-ui`：`dataplatform/ops-web/` |
| 部署 | `deploy/local/{60-starrocks,62-dataplatform}.yaml`、`warehouse.sh`；`.env` 写 `ATLAS_DATAPLATFORM=on` 才装 |

## 一天的数据怎么走

以「每个人花了多少模型费用」为例，每天 02:00（北京时间）开前一天的批次：

| 步骤 | 谁做 | 结果 |
|---|---|---|
| 1. 搬 | 执行器给每张导出视图起一个同步 Pod，跑完就删 | 原始库 `ods.ods_model_call` 等，一天一块 |
| 2. 加工 | 执行器给 StarRocks 发 SQL，数据不出分析库 | 加工库 `dw`：维度 `dim_*` → 明细 `dwd_*` → 汇总 `dws_*` |
| 3. 检查 | 行数和业务库对得上、主键不重复、汇总和明细对得上 | 不过就不换，报表看到的还是上一版 |
| 4. 换上 | 临时块和正式块整块对调，一瞬间的事 | 重跑、补数据多少次，结果都一样 |
| 5. 企业看到 | 每个企业一个库，里面只有视图，企业编号写死在视图里 | `mart_<企业编号>`，报表平台用只读账号连 |

任务之间的先后不用配：加工 SQL 里读了哪张表，就等哪张表。

## 加一张表

**业务系统给一张新表**：在它的 `exports.py` 里加一个 `ExportView`。随服务迁移建视图，下一个批次自动建表、开始同步，数据
平台不用改。

**加一张加工表**：在 `src/atlas_dataplatform/topics/<主题>/` 里加一个 `.sql`，文件头写表名、说明、主键、每列的类型和含义，
下面是 `SELECT`。规矩（不合规服务起不来）：

- 每个 `JOIN` 的条件里都要带 `tenant_uuid`，不然会把别家的行连进来；
- 只读一天的数据：`WHERE biz_date = :biz_date`；
- `publish: true` 的才会给企业看，它必须有 `tenant_uuid` 列。

**口径改了**：改 SQL 发版，然后在数据平台运营「补数据」把要重算的日期补一遍。

## 接口

只有运营接口 `/ops/v1`（运营中心签名），不经 API 网关：

| 路径 | 内容 |
|---|---|
| `/tenants/{企业}` | 开通：建发布库、视图、只读账号，登记到报表平台。关闭：先撤连接、删账号和库，再分批清它的行 |
| `/pipeline/…` | 批次、运行、重跑、补数据、表、业务库、告警（`api/pipeline.py`） |
| `/settings`、`/jobs` | 系统参数、系统任务 |

## 登记

- 运营中心：系统 `dataplatform`，能力 `lifecycle`、`settings`、`jobs`、`data_pipeline`，模块数据编码 `OpsDataPlatform`。
  它是**可选**系统：地址（系统参数 `systems.dataplatform.base_url`）留空就当没部署，开通企业时跳过。
- 已有的企业：第一次装上之后，在运营中心「接入的系统」对数据平台做一次「补建」，给每个企业开发布库。
- KMS：密钥 `dataplatform.account-password`，调用方 `dataplatform`（`deploy/local/kms-keys.json`）。
- 报表平台：提供方编码 `dataplatform`，签名密钥在 Secret `atlas-report-providers`（`apply.sh` 建，两边同一把）。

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
| `warehouse.report_query_mem_mb` | 1024 | 一条报表查询最多用多少内存，超了只停这一条 |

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
