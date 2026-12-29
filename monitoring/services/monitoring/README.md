# 监控告警（monitoring）

在页面上配告警规则（查什么数、超过多少告警、通知谁），不用发版。规则由 Prometheus 算，本服务负责查数、下发规则、发通知。只有
平台方用，企业看不到它。

方案见 `agent-platform/doc/design/observability-design.html` 第 5、6 节，C4 图见 `c4-model/monitoring/design-monitoring.html`。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_monitoring` | `monitoring/services/monitoring/` |
| 页面 | 监控告警 `/monitoring-ops-ui`：`monitoring/ops-web/` |
| 部署 | `deploy/services/monitoring.yaml`，页面在 `deploy/images.yaml` 的 `sites`；`.env` 写 `ATLAS_ALERTING=on` 才装 |
| Prometheus、Alertmanager、日志库、采集器 | `deploy/local/70-observability.yaml`，由 `deploy/local/observability.sh` 部署（`apply.sh` 会调） |
| 基础告警、消息模板 | `deploy/local/observability/`：`base-rules.yaml`、`message.tmpl`、`alertmanager.yaml`。改了跑 `make alerts-check` |
| 曲线 | 报表平台的「主机与容器」看板：平台企业的人登录后在报表平台里看（[怎么装](../../../report/services/report/README.md)） |
| 业务告警的规则文件 | 命名空间 `atlas-observability` 的 ConfigMap `atlas-business-rules`，本服务写 |

**现在还没有的**：数据平台的实时同步，没有它就只能写 PromQL；基础告警里的六条（平台从外面打不开、监控没声音了、证书快过期、
智能体任务失败多、模型供应商用不了、文档入库堵住），要的数还取不到；「服务」「智能体与模型」两张看板；数据库、Redis、对象存储、API 网关自己的指标。

## 在本机跑

```bash
make up                                         # PostgreSQL
uv run python -m atlas_monitoring migrate
uv run python -m atlas_monitoring serve         # http://localhost:8150
```

这样能看接口、存草稿。试运行要有 Prometheus（系统参数 `prometheus.base_url`）；发布还要有 `promtool`，并且能写 K8s 的
ConfigMap，本机一般没有，看测试就行。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口、promtool 在哪） | 本机 `config/monitoring.yaml`，照 `config/monitoring.example.yaml` 写；集群里 `deploy/local/config/monitoring.yaml` |
| 系统参数 | 本机 `python -m atlas_monitoring params list` 看有哪些；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/monitoring.json` |
| 机密 | `deploy/services/monitoring.yaml` 的 `secrets`，由 `secrets.sh` 建：运维群机器人的地址 `ATLAS_OPS_BOT_URL`、分析库只读账号 `ATLAS_ALERT_SQL_USER` / `ATLAS_ALERT_SQL_PASSWORD`、邮件口令 `ATLAS_SMTP_PASSWORD` 写在 `.env`；转告警的令牌自动生成 |
| 告警规则、通知渠道 | 页面上改，存在自己的库里 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 该响的没响 | 「告警规则」里那一条：最近一次查询有没有成功、数据到几点；再点「试运行」看当前值有没有超过阈值 |
| 响了没收到消息 | 「通知记录」：没有这一条，就是没对上路由、被静默，或只在白天通知；有但失败，看原因 |
| 系统告警（代码里叫基础告警）只在页面上有，群里没有 | `.env` 配没配 `ATLAS_OPS_BOT_URL`；配了就看 `kubectl -n atlas-observability logs deploy/atlas-alertmanager` 里的 `Notify failed` |
| 系统告警群里有，个人没收到 | 渠道的「系统告警」是不是「不接收」；警告只在白天发；再看「发送记录」里的原因 |
| 发布以后又变回草稿 | 列表上写了原因。多半是 Prometheus 3 分钟没换上新规则：它的 Pod 起没起来、ConfigMap 有没有挂上 |
| 提示「上一次发布还在等……」 | 同时只许一次发布，最多等 3 分钟自己结束 |
| 提示「promtool 检查没通过」 | 什么都没改。提示里是 promtool 的原话 |
| SQL 一直没跑成 | 原因在列表上：`数据晚了` 看数据平台的实时同步，`超过 10 秒` 改 SQL |
| 恢复了却一直显示在触发 | 要看到数真的回到上限以下才算恢复。数断着就一直等：先把数修好，或者停用这条配置 |

## 一条告警怎么走

| 步骤 | 谁做 |
|---|---|
| 1. 到点跑 SQL，结果放在 `/metrics` 上（`biz_<列名>`）；PromQL 的不用这一步 | 本服务 `metrics/` |
| 2. 取数、按规则算、数「持续几分钟」 | Prometheus |
| 3. 转给本服务 `/internal/alerts`；本服务每半分钟再主动问一遍，漏了的补上 | Alertmanager → `alerts/` |
| 4. 按路由决定发给谁、隔多久再提醒，先存下来 | `notify/` |
| 5. 群机器人、个人的交给消息服务；邮件、运维群自己发；没成的过一会儿再试 | `notify/` |

平台自己坏没坏的基础告警由 Alertmanager 直接发到运维群，本服务停了也照样发得出去。渠道选了接收系统告警的，本服务再给它发一份，见「系统告警发给个人」。

## 写 SQL

- 只能是一条 `SELECT`，表名写成 `库名.表名`，只能查系统参数 `analytics.schemas` 里的库；
- 一行是一个对象。查出来的每一列都要登记成「维度」或「值」，一个不差；
- 列名用英文，中文写在名称里；
- 行数会占时间序列：只挑接近上限的，别把所有对象都查出来。

用到的每张表都要在进度表（`analytics.progress_table`，默认 `dw.realtime_progress`）里有一行 `table_name`、`synced_at`，
由数据平台写。太旧的数不拿来判断。

## 接口

不经 API 网关：

| 路径 | 内容 |
|---|---|
| `/ops/v1/monitoring/configs…` | 告警规则：草稿、发布、回滚、停用、启用、每一版 |
| `/ops/v1/monitoring/preview`、`check` | 试运行；边写边检查条件 |
| `/ops/v1/monitoring/alerts…` | 正在触发的、历史、静默 |
| `/ops/v1/monitoring/messages…` | 通知记录、重发 |
| `/ops/v1/monitoring/channels…` | 通知渠道、发送测试 |
| `/ops/v1/monitoring/channels/bots` | 新建渠道时能选的机器人，来自消息服务 |
| `/ops/v1/monitoring/people` | 选要通知的人 |
| `/ops/v1/monitoring/base-rules` | 基础告警，只读 |
| `/ops/v1/configs`、`/jobs` | 系统参数、系统任务 |
| `/internal/alerts` | Alertmanager 转告警，带令牌；只在集群内 |

`/ops/v1` 都要运营中心签名。权限在运营中心按模块定：只读能看；读写能静默、重发通知；负责人能改配置、试运行、改渠道
（一段 SQL 查得到所有企业的数）。

## 群机器人和个人：经消息服务

通知渠道有三种：群机器人、个人、邮件。前两种用消息服务里的机器人发，**机器人在消息服务创建，这里只选用**。要先做这几件事：

1. 系统参数 `message.base_url` 填消息服务的地址；消息服务的 `systems` 里有 `monitoring`（`deploy/local/config/message.yaml` 已写）。
2. 运营中心「系统 → 应用管理」里录入应用 `monitoring`，并开给平台自己的企业（系统租户）：选人、发通知都以它的身份。
   应用 `message` 也要开给它。
3. 用平台企业的管理员账号打开消息服务的「消息管理 → 机器人」，点「创建机器人」，所属应用选「监控告警」：发到群选群机器人，发给个人选钉钉。
   发给个人的，钉钉应用还要开通「根据手机号姓名获取成员信息的接口访问权限」。
4. 「通知渠道」页新建渠道，选机器人（个人的再选人），点「发送测试」。

以前直接填 Webhook 地址的渠道照常发，仍由本服务直接发；编辑时选了机器人就换过去。部署配置里的运维群不经消息服务，消息服务停了也能发。

发给个人的，每个人收到自己语言的一份（用户中心「个人中心」里设的，查不到时用渠道的语言）；群机器人、邮件用渠道上选的「语言」，
默认是新建渠道的人自己的语言。运维群的语言是系统参数 `notify.ops_locale`；Alertmanager 直接发的那一份由部署时的 `ATLAS_OPS_LOCALE`
定，两处要一致，默认都是中文。告警规则的名称和条件名是配置的人写的，不翻译。

收件人用用户中心里的手机号去钉钉里找，两边要一致。没发到的人和原因在通知记录里；发到一部分的不再重发。
消息服务停着时，选了机器人的渠道发不出去，过一会儿再试；邮件、运维群、直接填地址的老渠道照发。

## 系统告警发给个人

「通知渠道」新建或编辑渠道（一般是「个人」，机器人选钉钉的），「系统告警」选「仅严重」或「全部」。群机器人、邮件的渠道也能选。

| 级别 | 什么时候发 |
|---|---|
| 严重 | 随时发，没恢复每小时再提醒，恢复了说一声 |
| 警告 | 只在白天（`notify.day_hours`），没恢复每天一次，恢复了不说 |

- 告警出现半分钟后才发，同一种告警的几个对象合成一条。页面上静默的、被 Alertmanager 压住的（起因已经在响）不发。
- 运维群仍由 Alertmanager 直接发，不受这个选项影响；渠道选的机器人就在运维群里，会收到两遍。
- **个人这一路要本服务、数据库、消息服务、用户中心都好着**，它们坏了时只有运维群收得到，所以运维群要一直配着。

## 登记

- 用户中心：应用 `monitoring`，只在要发给个人时用到，见上一节。

- 运营中心：系统 `monitoring`，能力 `settings`、`jobs`、`alerting`，模块数据编码 `OpsMonitoring`。**可选**系统：地址
  （系统参数 `systems.monitoring.base_url`）留空就当没部署。没有 `lifecycle`：这里没有一张表按企业分。
- KMS：密钥 `monitoring.bot-url`，调用方 `monitoring`（`deploy/local/kms-keys.json`）。只用来解密以前直接填的群机器人地址，新建的渠道不再存地址。
- K8s：只能读、改 `atlas-business-rules` 这一个 ConfigMap，碰不到基础规则。
- Alertmanager：标签 `origin="business"` 的转到 `http://atlas-monitoring.atlas-system.svc.cluster.local:8080/internal/alerts`，
  带 Secret `atlas-monitoring` 里的 `alert_token`；不要再发给别的接收人，否则会收到两遍。
- 镜像里的 `promtool` 要和部署的 Prometheus 同一个版本（`docker/service/Dockerfile` 的 `with-promtool`）。

## 运维命令（`kubectl -n atlas-system exec -i deploy/atlas-monitoring -- …`）

```bash
python -m atlas_monitoring migrate        # Pod 的 initContainer 也会跑
python -m atlas_monitoring rules          # 按现在启用着的配置打印规则文件，不写出去
python -m atlas_monitoring params list
```

## 测试

```bash
uv run pytest monitoring/services/monitoring/tests
```

都是单元测试。分析库、Prometheus、Alertmanager、K8s、群机器人都是进程内的替身，证明不了：SQL 在真的 StarRocks 上能不能跑、
生成的 PromQL 真的 Prometheus 认不认（发布时由 promtool 检查）、三家群机器人收不收。
