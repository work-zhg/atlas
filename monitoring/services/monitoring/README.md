# 监控告警（monitoring）

在页面上配告警规则（查什么数、超过多少告警、通知谁），不用发版。告警分两种，各用各的表、页面和通知渠道：

| | 平台告警 | 业务告警 |
|---|---|---|
| 盯什么 | 平台自己坏没坏：服务、模型网关、磁盘 | 业务上的数：本月模型费用、昨天的调用失败率 |
| 谁配 | 平台运维，在运营中心里 | 每家企业自己，在应用「业务告警」里 |
| 数从哪来 | Prometheus | 分析库里**这家企业自己的发布库**，截至昨天 |
| 谁判断 | Prometheus | 本服务 |
| 代码 | `configs/`、`rules/`、`release/`、`alerts/`、`notify/`、`metrics/` | `business/`、`api/business/` |

平台告警的方案见 `agent-platform/doc/design/observability-design.html` 第 5、6 节，业务告警见
`agent-platform/doc/design/monitoring-tenant-design.html`，C4 图见 `c4-model/monitoring/design-monitoring.html`。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_monitoring` | `monitoring/services/monitoring/` |
| 运营页面 | 监控告警 `/monitoring-ops-ui`：`monitoring/ops-web/` |
| 企业页面 | 业务告警 `/monitoring-ui`：`monitoring/web/`，本机端口 3710 |
| 部署 | `deploy/services/monitoring.yaml`，页面在 `deploy/images.yaml` 的 `sites`；`.env` 写 `ATLAS_ALERTING=on` 才装 |
| Prometheus、Alertmanager、日志库、采集器 | `deploy/local/70-observability.yaml`，由 `deploy/local/observability.sh` 部署（`apply.sh` 会调） |
| 基础告警、消息模板 | `deploy/local/observability/`：`base-rules.yaml`、`message.tmpl`、`alertmanager.yaml`。改了跑 `make alerts-check` |
| 曲线 | 报表平台的「主机与容器」看板：平台企业的人登录后在报表平台里看（[怎么装](../../../report/services/report/README.md)） |
| 自定义告警的规则文件 | 命名空间 `atlas-observability` 的 ConfigMap `atlas-business-rules`，本服务写 |

**现在还没有的**：业务告警的实时数据（现在一天算一次，盯不了「今天」）、费用和调用以外的类别、在对话里配平台告警；基础告警里的六条（平台从外面打不开、监控没声音了、证书快过期、
智能体任务失败多、模型供应商用不了、文档入库堵住），要的数还取不到；「服务」「智能体与模型」两张看板；数据库、Redis、对象存储、API 网关自己的指标。

## 在本机跑

```bash
make up                                         # PostgreSQL
uv run python -m atlas_monitoring migrate
uv run python -m atlas_monitoring serve         # http://localhost:8150
```

这样能看接口、存草稿。平台告警的试运行要有 Prometheus（系统参数 `prometheus.base_url`）；发布还要有 `promtool`，并且能写 K8s 的
ConfigMap，本机一般没有，看测试就行。业务告警要数据平台登记过这家企业的账号才有数，本机没有分析库时页面显示「未接入分析库」。

企业页面：`pnpm --filter atlas-monitoring-web dev`，打开 http://localhost:3710/monitoring-ui/。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口、promtool 在哪） | 本机 `config/monitoring.yaml`，照 `config/monitoring.example.yaml` 写；集群里 `deploy/local/config/monitoring.yaml` |
| 系统参数 | 本机 `python -m atlas_monitoring params list` 看有哪些；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/monitoring.json` |
| 机密 | `deploy/services/monitoring.yaml` 的 `secrets`，由 `secrets.sh` 建：运维群机器人的地址 `ATLAS_OPS_BOT_URL`、邮件口令 `ATLAS_SMTP_PASSWORD` 写在 `.env`；转告警的令牌、数据平台来登记的签名密钥（Secret `atlas-alert-providers`）自动生成 |
| 告警规则、通知渠道 | 页面上改，存在自己的库里 |
| 业务告警能选哪些指标 | 数据平台发布表的 `alerts:`，见 [数据平台](../../../dataplatform/services/dataplatform/README.md) 的「让一列可以用来告警」 |

业务告警的上限，在运营中心「系统 → 系统参数」改，对所有企业一样：

| 键 | 默认 | 说明 |
|---|---|---|
| `biz.max_rules` | 50 | 每家企业最多几条规则 |
| `biz.max_objects` | 200 | 一条规则最多分开判断几个对象（部门、人……） |
| `biz.max_channels` | 20 | 每家企业最多几个通知渠道 |
| `biz.notices_per_hour` | 60 | 每家企业每小时最多几条通知，多出来的合成一条 |
| `biz.query_timeout_seconds` | 10 | 查一次分析库最多几秒 |
| `biz.query_parallel` | 10 | 同时有几个查询在分析库上跑，重启生效 |
| `biz.page_url` | 空 | 企业页面的完整地址，写进消息里的链接，也给对话里的链接用 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 平台告警该响的没响 | 「告警规则」里那一条是不是启用；再点「试运行」看当前值有没有超过阈值 |
| 企业说业务告警没响 | 运营中心「监控告警 → 业务告警」找到这家：连续失败次数和原因、数据截至哪天、最近几点判断、通知有没有到上限。看不到规则和数，要企业自己看 |
| 企业的页面显示「未接入分析库」 | 数据平台还没登记账号：运营中心「企业列表」对这家「补建系统数据」选数据平台；已经登记过的，看数据平台日志里的「告警账号没登记好」 |
| 群里收到「业务告警失灵」 | 有企业连续 3 次没算成。多半是分析库连不上，或者账号被删；没算成时原来在响的照常响，不会误发恢复 |
| 模型费用一直是 0，不响 | 模型没设单价。选「模型费用」时页面会列出有调用、费用是 0 的模型 |
| 响了没收到消息 | 「通知记录」：没有这一条，就是没对上路由、被静默，或只在白天通知；有但失败，看原因 |
| 系统告警（代码里叫基础告警）只在页面上有，群里没有 | `.env` 配没配 `ATLAS_OPS_BOT_URL`；配了就看 `kubectl -n atlas-observability logs deploy/atlas-alertmanager` 里的 `Notify failed` |
| 系统告警群里有，个人没收到 | 渠道的「系统告警」是不是「不接收」；警告只在白天发；再看「发送记录」里的原因 |
| 发布以后又变回草稿 | 列表上写了原因。多半是 Prometheus 3 分钟没换上新规则：它的 Pod 起没起来、ConfigMap 有没有挂上 |
| 提示「上一次发布还在等……」 | 同时只许一次发布，最多等 3 分钟自己结束 |
| 提示「promtool 检查没通过」 | 什么都没改。提示里是 promtool 的原话 |
| 恢复了却一直显示在触发 | 要看到数真的回到上限以下才算恢复。数断着就一直等：先把数修好，或者停用这条配置 |

## 平台告警怎么走

| 步骤 | 谁做 |
|---|---|
| 1. 取数、按规则算、数「持续几分钟」 | Prometheus |
| 2. 转给本服务 `/internal/alerts`；本服务每半分钟再主动问一遍，漏了的补上 | Alertmanager → `alerts/` |
| 3. 按路由决定发给谁、隔多久再提醒，先存下来 | `notify/` |
| 4. 群机器人、个人的交给消息服务；邮件、运维群自己发；没成的过一会儿再试 | `notify/` |

平台自己坏没坏的基础告警由 Alertmanager 直接发到运维群，本服务停了也照样发得出去。渠道选了接收系统告警的，本服务再给它发一份，见「系统告警发给个人」。

规则只能写 PromQL。以前写 SQL 的规则升级时自动停用，改写成 PromQL 再启用；要盯业务上的数，用业务告警。

## 业务告警怎么走

| 步骤 | 谁做 |
|---|---|
| 1. 开通企业时建一个告警专用的只读账号，只看得见这家企业的发布库，登记到本服务 | 数据平台 |
| 2. 发布了新一天的数据就算一次；改了规则马上算一次。同一个数的几条规则只查一次 | `business/evaluate.py` |
| 3. 和上一次比：新超的、恢复的、换了一个月的，先存下来 | `business/judging.py` |
| 4. 到了发送时段（默认白天）发给规则里选的群和人；没恢复每天提醒一次，最多 7 次 | `business/notify.py` |

- **没取到数不当成没超**：分析库连不上、数据没更新，就不算，原来在响的继续响。过 1、2、5、10、30 分钟再试。
- 「本月」按数据的日期算：1 日看到的还是上个月整月，2 日开始新的一个月，这时自动恢复，通知里写明是新的一个月。
- 静默期间升级为「严重」照样通知。
- 平台的消息和业务的消息都在等时，平台的先发。

### 企业之间怎么隔开

| 哪一道 | 怎么做 |
|---|---|
| 身份 | 企业只从网关给的 `X-Tenant-Id` 取，不看地址和请求体 |
| 本服务的库 | `mon_biz_*` 的每张表都有 `tenant_uuid`，由 `atlas_tenancy` 自动加条件；别家的编号一律「不存在」 |
| 分析库 | 每家企业一个账号、一个库，这个账号查不了别家；没有跨企业的账号 |
| 查询 | 企业只能选指标、分组和范围，没有地方写 SQL |
| 通知 | 渠道只能选本企业的机器人和员工，发送时再核对一次 |
| 平台运维 | 只看得到每家的数量、用量和算没算成，看不到规则、上限和数 |

`tests/test_business_isolation.py` 拿另一家企业的身份把每个接口都试一遍；加了新接口没有写进去，测试会失败。

### 在对话里配业务告警

智能平台的对话里，启用了「业务告警」技能的智能体用八个工具查看、试算、新建、修改、发布、启停规则。
方案见 [monitoring-tenant-design.html](../../../agent-platform/doc/design/monitoring-tenant-design.html) 第 12 节，类图见 [code-outline.html](../../../c4-model/monitoring/code-outline.html)。

| 工具 | 接口（前缀 `/v1/outlines`） | 要什么 |
|---|---|---|
| `alert_find` | `GET /search` | 能看任何一类；只列出看得到的 |
| `alert_metrics` | `GET /metrics` | 同上 |
| `alert_read_rule` | `GET /rule` | 能看规则所属的那一类 |
| `alert_try` | `POST /trial` | 能看这个指标所属的那一类 |
| `alert_create_rule` | `POST /rules` | 能管那一类 |
| `alert_update_rule` | `PATCH /rule` | 同上 |
| `alert_publish_rule` | `POST /rule/publish` | 同上 |
| `alert_switch_rule` | `POST /rule/switch` | 同上 |

- 代码在 `business/outline/`：只管名称和编号互换、试算结果怎么说、不能做时说明原因。存、发布、启停、预览都调页面用的那一套。
- 登记：`deploy/server/mcp-business-alerts.yaml`，平台服务名 `business-alerts`；装了监控告警的环境由 `deploy/server/mcp-cutover.sh` 一起登记。
- 技能在 [monitoring/skill/](../../skill/README.md)，发布到技能市场。启用技能就带上这组工具，对应关系是 Agent 服务的系统参数 `skill.platform_services`。
- 只接以人为权限的调用（`X-Auth-Uid` 就是 `X-Uid`），数字员工调了返回 `PEOPLE_ONLY`。
- 改和发布都要带读到的 `rev`。草稿被别人改过，不保存、不发布，返回最新内容。
- 取不到数时对话里不发布（不知道会不会马上通知一群人），页面上问过一句以后可以。
- 去掉分组、去掉筛选写 `clear`，不要传空字符串：MCP 网关转发时会丢掉空值。
- 改了接口的参数，登记文件和技能要一起改，`tests/test_outline_tools.py` 会比。

## 接口

企业用的经 API 网关 `/monitoring/v1`，要登录：

| 路径 | 内容 |
|---|---|
| `/v1/me`、`/catalog`、`/options` | 我能看、能管哪几类；能选的指标；筛选时能选的部门、人、模型、智能体 |
| `/v1/rules…` | 规则：预览、新建、修改、启用、停用、复制、删除、每一版、回滚 |
| `/v1/alerts…` | 触发中的、已恢复的、曲线、通知记录、静默 |
| `/v1/notices/{编号}/resend` | 重新发送 |
| `/v1/channels…`、`/bots`、`/people` | 通知渠道、发送测试；能选的机器人和人 |
| `/v1/outlines…` | 用名称、不用编号读写规则，给 MCP 网关登记成工具 |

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
| `/ops/v1/monitoring/business/usage` | 每家企业业务告警的用量和有没有算成 |
| `/ops/v1/tenants/{企业}` | 开通：不用做什么。关闭：删掉这家企业的规则、告警、通知记录、渠道和账号 |
| `/ops/v1/alert-catalogs/{来源}`、`/tenants/{企业}/alert-sources/{来源}` | 数据平台来登记：能告警的指标；企业的只读账号。用 `atlas-alert-providers` 里的密钥签名 |
| `/internal/alerts` | Alertmanager 转告警，带令牌；只在集群内 |

除了数据平台来登记的两个，`/ops/v1` 都要运营中心签名。权限在运营中心按模块定：只读能看；读写能静默、重发通知；负责人能改配置、
试运行、改渠道。

## 群机器人和个人：经消息服务

这一节说平台告警的渠道。企业的渠道在「业务告警 → 通知渠道」里自己配，只有群机器人和个人（不开放邮件）：企业的消息管理员先在
消息服务里建机器人，所属应用选「业务告警」。

通知渠道有三种：群机器人、个人、邮件。前两种用消息服务里的机器人发，**机器人在消息服务创建，这里只选用**。要先做这几件事：

1. 系统参数 `message.base_url` 填消息服务的地址；消息服务的 `systems` 里有 `monitoring`（`deploy/local/config/message.yaml` 已写）。
2. 运营中心「系统 → 应用管理」里录入应用 `monitoring`，并开给平台自己的企业（系统租户）：选人、发通知都以它的身份。
   应用 `message` 也要开给它。
3. 用平台企业的管理员账号打开消息服务的「消息管理 → 机器人」，点「创建机器人」，所属应用选「业务告警」（应用 `monitoring`）：发到群选群机器人，发给个人选钉钉。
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

### 用户中心

代码里只用到下面的编码，不往用户中心写应用目录。由运营人员在运营中心「系统 → 应用管理」里录入，编码必须一致。**没装分析库的环境
不要把它开给企业**（没有数可以告警），只开给平台自己的企业，给发通知用。

| 应用编码 | 名称 | 英文名称 | 入口地址 | 说明 |
|---|---|---|---|---|
| `monitoring` | 业务告警 | Business Alerts | `/monitoring-ui/` | 企业自己配告警；平台告警选人、发通知也用它的身份 |

| 操作码 | 英文名称 | 能做什么 |
|---|---|---|
| `cost_alert:view` | View cost alerts | 看费用类的数、规则、告警和通知记录 |
| `cost_alert:manage` | Manage cost alerts | 上面的全部，加上建、改、发布、停用、删除规则，静默、重新发送 |
| `calls_alert:view` | View usage alerts | 看调用类的 |
| `calls_alert:manage` | Manage usage alerts | 管调用类的 |
| `alert_channel:manage` | Manage notification channels | 添加、编辑、删除本企业的通知渠道 |

操作码的前半段就是数据平台目录里的类别：以后多一类 `run`，就录入 `run_alert:view`、`run_alert:manage`，代码不用改。

| 角色 | 英文名称 | 带哪些操作 | 给谁 |
|---|---|---|---|
| 告警管理员 | Alert administrator | 全部五个 | 指定为应用的管理员角色：企业的第一个管理员自动得到 |
| 费用告警管理员 | Cost alert administrator | `cost_alert:manage` | 财务 |
| 告警查看者 | Alert viewer | `cost_alert:view`、`calls_alert:view` | 部门经理、值班的人 |

### 其他

- 运营中心：系统 `monitoring`，能力 `lifecycle`、`settings`、`jobs`、`alerting`，模块数据编码 `OpsMonitoring`。**可选**系统：地址
  （系统参数 `systems.monitoring.base_url`）留空就当没部署。
- 数据平台：系统参数 `monitoring.base_url` 填本服务的地址，两边用 Secret `atlas-alert-providers` 里的同一把密钥。
- KMS（`deploy/local/kms-keys.json`）：`monitoring.analytics-password` 加密每家企业的分析库账号；`monitoring.bot-url` 只用来解密
  以前直接填的群机器人地址，新建的渠道不再存地址。调用方都是 `monitoring`。
- K8s：只能读、改 `atlas-business-rules` 这一个 ConfigMap，碰不到基础规则。
- Alertmanager：标签 `origin="business"` 的转到 `http://atlas-monitoring.atlas-system.svc.cluster.local:8080/internal/alerts`，
  带 Secret `atlas-monitoring` 里的 `alert_token`；不要再发给别的接收人，否则会收到两遍。
- 镜像里的 `promtool` 要和部署的 Prometheus 同一个版本（`docker/service/Dockerfile` 的 `with-promtool`）。

## 第一次上线业务告警

在已有的环境上升级时，按顺序做：

1. 部署监控告警、数据平台、运营中心、API 网关和两个页面。`apply.sh` 会再跑一遍 `warehouse.sh init`，建好告警用的资源组。
2. 照上面录入应用、操作、角色，把「告警管理员」指定为管理员角色，开给企业。已有企业的首个管理员这时自动得到这个角色。
3. 数据平台每 5 分钟给还没登记的企业补建账号，不用手动做。运营中心「监控告警 → 业务告警」里看得到登记好的企业。
4. 看一眼「告警规则」：以前写 SQL 的规则已停用，要盯的数改到业务告警里配。
5. 要在对话里配：跑 `deploy/server/mcp-cutover.sh` 登记工具，把 [技能](../../skill/README.md) 发布到技能市场，在智能体里启用；系统参数 `biz.page_url` 填好，对话里才有链接。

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

都是单元测试。分析库、Prometheus、Alertmanager、K8s、消息服务都是进程内的替身，证明不了：业务告警的查询在真的 StarRocks 上能不能跑、
账号的权限和资源组是不是真的生效、
生成的 PromQL 真的 Prometheus 认不认（发布时由 promtool 检查）、三家群机器人收不收。
