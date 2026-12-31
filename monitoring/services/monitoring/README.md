# 监控告警（monitoring）

在页面上或者对话里配告警规则：写一句查询，填触发条件，选通知谁，不用发版。每家企业用同一套页面，平台企业多一种数据来源、多看几张视图：

| | 数据视图（SQL） | 监控指标（PromQL） |
|---|---|---|
| 盯什么 | 费用、用量、失败率这些业务上的数 | 服务、请求、磁盘、数据库连接这些平台自己的状况 |
| 谁能用 | 有「告警配置」或「平台告警配置」、又有视图数据权限的人 | 只有平台企业里有「平台告警配置」的人 |
| 谁来算 | 本服务，视图的数据有更新就算一次 | Prometheus，每半分钟算一次 |
| 数从哪来 | 分析库的 `tenant_views`、`platform_views`，只读账号 `view_alert` | Prometheus |

设计见 [data-views-design.html](../../../agent-platform/doc/design/data-views-design.html)，C4 图见 [design-monitoring.html](../../../c4-model/monitoring/design-monitoring.html)。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_monitoring` | `monitoring/services/monitoring/` |
| 页面 | 监控告警 `/monitoring-ui`：`monitoring/web/`，本机端口 3710。查询编辑器、数据视图两页在 [packages/views-ui](../../../packages/views-ui/README.md)，和报表平台共用 |
| 对话里用的技能 | [monitoring/skill/](../../skill/README.md) |
| SQL 怎么拦、怎么加企业条件 | [infra-platform/libs/dataviews/](../../../infra-platform/libs/dataviews/)，和报表平台共用 |
| 部署 | `deploy/services/monitoring.yaml`，页面在 `deploy/images.yaml` 的 `sites`；`.env` 写 `ATLAS_ALERTING=on` 才装 |
| Prometheus、Alertmanager、日志库、采集器 | `deploy/local/70-observability.yaml`，由 `deploy/local/observability.sh` 部署（`apply.sh` 会调） |
| 内置规则 | `src/atlas_monitoring/authoring/builtin.py`，用例在 `deploy/local/observability/builtin-rules.test.yaml`。改了跑 `make alerts-check` |
| PromQL 规则写到哪 | 命名空间 `atlas-observability` 的 ConfigMap `atlas-business-rules`，本服务写 |

**现在还没有的**：按分钟更新的数据视图（现在的视图一天一次，盯不了「今天」，示例都用昨天和本月）；`builtin.py` 以外的平台告警：平台从外面打不开、证书快过期、模型供应商用不了、文档入库堵住，要的指标还取不到。

## 在本机跑

```bash
make up                                         # PostgreSQL
uv run python -m atlas_monitoring migrate
uv run python -m atlas_monitoring serve         # http://localhost:8150
pnpm --filter atlas-monitoring-web dev          # http://localhost:3710/
```

没有分析库时看不到数据视图，只能存草稿；用监控指标要有 Prometheus（系统参数 `prometheus.base_url`），发布还要有 `promtool`、能写 K8s 的 ConfigMap。本机一般都没有，看测试就行。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口、promtool 在哪） | 本机 `config/monitoring.yaml`，照 `config/monitoring.example.yaml` 写；集群里 `deploy/local/config/monitoring.yaml` |
| 系统参数 | 本机 `python -m atlas_monitoring params list` 看有哪些；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/monitoring.json` |
| 机密 | `deploy/services/monitoring.yaml` 的 `secrets`，由 `secrets.sh` 建：平台运维群机器人的地址 `ATLAS_OPS_BOT_URL`、邮件口令 `ATLAS_SMTP_PASSWORD` 写在 `.env`；转告警的令牌、读数据视图的口令（Secret `atlas-view-readers`）自动生成 |
| 告警规则、通知渠道 | 页面上改，存在自己的库里 |
| 多一张能告警的视图、多一个字段 | [数据平台](../../../dataplatform/services/dataplatform/README.md) 的「把一张加工表开放给人查」，这里不用改 |

常改的系统参数，对所有企业一样：

| 键 | 默认 | 说明 |
|---|---|---|
| `biz.max_rules` | 50 | 每家企业最多几条规则，内置规则不算 |
| `biz.max_objects` | 200 | 一条规则的查询结果最多几行 |
| `biz.max_channels` | 20 | 每家企业最多几个通知渠道 |
| `biz.notices_per_hour` | 60 | 每家企业每小时最多几条通知，多出来的合成一条 |
| `biz.query_timeout_seconds` | 10 | 查一次分析库最多几秒 |
| `biz.query_parallel`、`biz.tenant_parallel` | 10、2 | 同时有几个查询在分析库上跑：一共、每家企业。满了就排队 |
| `authz.ttl_s` | 30 | 角色和数据权限记多久，改了授权最多这么久生效 |
| `biz.page_url` | 空 | 页面的完整地址，写进消息和对话里的链接 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 该响的没响 | 「告警规则」里是不是启用、标没标异常；打开规则点「运行」，看结果里有没有标着级别的行 |
| 规则标着异常 | 点开写着原因：视图没了、字段没了、数据没按时更新、分析库连不上。没算成时原来在响的照常响，不会误发恢复 |
| 看不到别人说的那条规则 | 规则用到的视图，缺一张数据权限就看不到。在用户中心「权限 → 数据」找「数据视图」授权，最多半分钟生效 |
| 「数据视图」是空的 | 分析库没装，或者数据平台还没发布：看运营中心「数据任务」和数据平台日志里的 `publish-views` |
| 提示「暂时连不上分析库」「分析库拒绝了查询账号」 | 分析库连不上，或 `atlas-view-readers` 的口令和数据平台建账号时的不一致：重启数据平台会照着再设一遍 |
| 提示「正在进行的查询较多」 | 同时跑的查询满了，等一会儿再试；经常这样就调 `biz.query_parallel` |
| 平台运维群收到「数据隔离复核不通过」 | 有一句改写完的 SQL 没通过发出前的复核，已经拦下，没有发到分析库。**当成安全事件查**：日志里搜 `复核没通过`，有用到的视图和企业 |
| 平台运维群收到「业务告警失灵」 | 有企业连续几次没算成，多半是分析库连不上 |
| 费用一直是 0，不响 | 模型没设单价，编辑规则时结果下面会列出是哪几个模型 |
| 响了没收到消息 | 告警详情的「通知记录」：没有这一条，就是被静默，或不在通知时段；有但失败，看原因 |
| 用监控指标的规则发布以后变回草稿 | 列表上写了原因。多半是 Prometheus 3 分钟没换上新规则：它的 Pod 起没起来、ConfigMap 有没有挂上 |
| 提示「promtool 检查没通过」 | 什么都没改。提示里是 promtool 的原话 |

## 一条 SQL 的规则怎么走

| 步骤 | 代码 |
|---|---|
| 1. 视图的「数据截至」往前走了，或者规则刚发布，就算一次；原因没变的失败过 1、2、5、10、30 分钟再试 | `evaluate/` |
| 2. 解析、只许读看得到的视图、给每张企业视图加上本企业的条件、复核、发给分析库 | `rules/engines.py` → `atlas_dataviews` |
| 3. 按条件逐行判断，和上一次比：新触发的、升级的、恢复的，先存下来 | `rules/table.py`、`alerts/judging.py` |
| 4. 在通知时段内发给条件里选的渠道；没恢复按「重复提醒」再说，最多 7 次；恢复满 30 分钟才说 | `alerts/telling.py`、`notify/` |

- **没取到数不当成没超**：没算成就不改告警的状态。数据到点没更新，平台运维会收到通知，企业的规则等着。
- **`CURDATE()` 是数据截至的那一天**，不是现在。一天更新一次的视图数据截至当天零点，所以「昨天」才有整天的数。
- 有一行空着、或者被零除，这一行算不出来，就当没达到条件；整句都算不出来才算失败。
- 静默期间升级为更高的级别，照样通知。

## 一条 PromQL 的规则怎么走

1. 发布时先由 Prometheus 试查、`promtool` 检查，再写进 ConfigMap；等 Prometheus 换上（1～2 分钟）才算生效，3 分钟没换上就放回上一版。同时只许一次发布。
2. 触发以后 Alertmanager 转给 `/internal/alerts`；本服务每半分钟再主动问一遍，漏了的补上。之后存告警、发通知和 SQL 的规则一样。
3. **内置规则另外由 Alertmanager 直接发到平台运维群**（`ATLAS_OPS_BOT_URL`），本服务和数据库停了也发得出去；渠道里的平台运维群这时不再发一遍。

内置规则由服务启动后补齐，能改能停，不能删；改过的能「恢复默认」。发版改了内置规则，没改过的跟着换，改过的不动。

## 角色和数据权限

| 角色 | 操作码 | 能做什么 | 给谁 |
|---|---|---|---|
| 告警配置（Alert configuration） | `alert:manage` | 用本企业的数据视图建规则，管规则、告警、通知渠道 | 应用的管理员角色，企业的第一个管理员自动得到 |
| 平台告警配置（Platform alert configuration） | `platform_alert:manage` | 上面的全部，加上看平台视图、写 PromQL、改内置规则 | 平台企业的运维。角色上勾「只给平台企业」 |

- 有角色能进来，**看得到哪些数还要有视图的数据权限**（用户中心「权限 → 数据」，类型「数据视图」）。没有权限的视图只看得到名称和字段。
- 规则用到几张视图，就要几张的权限；缺一张，这条规则和它的告警在页面、对话、消息链接里都看不到。已经发布的照常算、照常通知。
- 别的企业的人即使拿到平台的操作码也不算数：是不是平台企业看用户中心的标记。

企业之间怎么隔开，见设计第 5、6、12 节。代码这边两层：

| 哪一道 | 怎么做 |
|---|---|
| 本服务的库 | 每张表都有 `tenant_uuid`，由 `atlas_tenancy` 自动加条件；别家的编号一律「不存在」 |
| 分析库 | 每句 SQL 都由 `atlas_dataviews` 加上企业条件，加完换一套写法复核；账号只能读两个视图库 |

`tests/test_isolation.py` 用几十种想绕过去的写法、用另一家企业的编号把每个接口都试一遍；加了新接口没有写进去，测试会失败。

## 在对话里配

智能平台的对话里，启用了「业务告警」技能的智能体用八个工具查看、试算、新建、修改、发布、启停规则。类图见 [code-outline.html](../../../c4-model/monitoring/code-outline.html)。

| 工具 | 接口（前缀 `/v1/outlines`） |
|---|---|
| `alert_find` | `GET /search` |
| `alert_views` | `GET /views` |
| `alert_read_rule` | `GET /rule` |
| `alert_try` | `POST /trial` |
| `alert_create_rule` | `POST /rules` |
| `alert_update_rule` | `PATCH /rule` |
| `alert_publish_rule` | `POST /rule/publish` |
| `alert_switch_rule` | `POST /rule/switch` |

- 代码在 `outline/`：只管名称和编号互换、试算结果怎么说、不能做时说明原因。存、发布、启停都调页面用的那一套，权限也一样。
- 登记：`deploy/server/mcp-business-alerts.yaml`，平台服务名 `business-alerts`；装了监控告警的环境由 `deploy/server/mcp-cutover.sh` 一起登记。
- 只接以人为权限的调用（`X-Auth-Uid` 就是 `X-Uid`），数字员工调了返回 `PEOPLE_ONLY`。
- 改和发布都要带读到的 `rev`：被别人改过就不保存、不发布，返回最新内容。
- 改了接口的参数，登记文件和技能要一起改，`tests/test_outline_tools.py` 会比；技能里的 SQL 由 `scripts/tests/test_data_views.py` 拿真的视图查。

## 接口

经 API 网关 `/monitoring/v1`，要登录、要有上面两个角色之一：

| 路径 | 内容 |
|---|---|
| `/v1/me` | 能不能配、是不是平台的，几项上限和可选项 |
| `/v1/views…`、`/v1/metrics` | 数据视图、字段、前 100 行；Prometheus 里的指标 |
| `/v1/rules/run`、`/v1/rules/judge` | 运行查询；按条件判断查出来的结果，不再查一遍 |
| `/v1/rules…` | 规则：新建、修改、发布、启用、停用、复制、删除、每一版、回滚、恢复默认 |
| `/v1/alerts…`、`/v1/notices/{编号}/resend` | 未恢复的、已恢复的、走势、通知记录、静默、重新发送 |
| `/v1/channels…`、`/bots`、`/people` | 通知渠道、发送测试；能选的机器人和人 |
| `/v1/outlines…` | 用名称、不用编号读写规则，给 MCP 网关登记成工具 |

不经 API 网关：

| 路径 | 内容 |
|---|---|
| `/ops/v1/tenants/{企业}` | 开通：不用做什么。关闭：删掉这家企业的规则、告警、通知记录、渠道 |
| `/ops/v1/configs`、`/jobs` | 系统参数、系统任务。`/ops/v1` 都要运营中心签名 |
| `/internal/alerts` | Alertmanager 转告警，带令牌；只在集群内 |

## 通知渠道：经消息服务

| 类型 | 谁发 |
|---|---|
| 群机器人、个人 | 消息服务。**机器人在消息服务创建，这里只选用**，只列出所属应用是监控告警（`monitoring`）的 |
| 邮件 | 本服务，只有平台企业能建 |
| 平台运维群 | 内置，平台企业才有，地址来自 `ATLAS_OPS_BOT_URL`，不能编辑和删除 |

要先做这几件事：

1. 系统参数 `message.base_url` 填消息服务的地址；消息服务的 `systems` 里有 `monitoring`（`deploy/local/config/message.yaml` 已写）。
2. 应用 `monitoring`、`message` 开给这家企业。
3. 企业的消息管理员在「消息管理 → 机器人」点「创建机器人」，所属应用选「监控告警」：发到群选群机器人，发给个人选钉钉应用。发给个人的，钉钉应用还要开通「根据手机号姓名获取成员信息的接口访问权限」。
4. 在「通知渠道」新建渠道，选机器人（个人的再选人），点「发送测试」。

- 发给个人的，每个人收到自己语言的一份；群机器人、邮件用渠道上选的语言。平台运维群的语言是系统参数 `notify.ops_locale`，Alertmanager 直接发的那一份由部署时的 `ATLAS_OPS_LOCALE` 定，两处要一致。规则名称是配置的人写的，不翻译。
- 收件人用用户中心里的手机号去钉钉里找。没发到的人和原因在通知记录里；发到一部分的不再重发。

## 登记

### 用户中心

代码里只用到下面的编码，不往用户中心写应用目录。由运营人员在运营中心「系统 → 应用管理」里录入，编码必须一致：应用 `monitoring`（监控告警，Monitoring，入口 `/monitoring-ui/`），两个操作码和两个角色见上面「角色和数据权限」。
数据编码 `DataView` 登记在应用 `dataplatform` 下，「允许查询的应用」里要有 `monitoring`。没装分析库的环境不要把它开给企业，只开给平台企业。

### 其他

- 运营中心：系统 `monitoring`，能力 `lifecycle`、`settings`、`jobs`。**可选**系统：地址（系统参数 `systems.monitoring.base_url`）留空就当没部署。
- 分析库的账号 `view_alert` 由数据平台建，口令是两边共用的 Secret `atlas-view-readers` 的 `alert`。
- K8s：只能读、改 `atlas-business-rules` 这一个 ConfigMap。
- Alertmanager：标签 `origin="business"` 的转到 `http://atlas-monitoring.atlas-system.svc.cluster.local:8080/internal/alerts`，带 Secret `atlas-monitoring` 里的 `alert_token`；不要再发给别的接收人，否则会收到两遍。
- 镜像里的 `promtool` 要和部署的 Prometheus 同一个版本（`docker/service/Dockerfile` 的 `with-promtool`）。

## 从旧版本升级

旧版本把告警分成「平台告警」（运营中心里配）和「业务告警」（选指标、填上限）两套。按顺序做：

1. 用户中心先升级（要有「只给平台企业」和「允许查询的应用」），照上面录入操作码、角色和数据编码；再升级数据平台，等「数据视图」发布出来；最后升级本服务和页面。
2. 旧规则由后台任务 `monitoring.adopt` 自动换过来，几分钟内完成，可以反复跑：
   - 业务告警换成等价的 SQL，先用现有的数对一遍：和旧的结果一样才接着启用，不一样的留成草稿并写明原因；
   - 平台告警放进平台企业，名称、条件、渠道、每一版都在；
   - 以前写在 `base-rules.yaml` 里的基础告警换成内置规则，`apply.sh` 会撤掉旧文件。
3. 平台告警的旧历史不搬，只在旧表里。以前直接填 Webhook 地址的平台渠道搬过来以后标着「需要选择机器人」，选好之前这一路不发；内置规则仍由 Alertmanager 直接发到平台运维群。
4. 旧表和 KMS 里 `monitoring.*` 的密钥留一个版本，下一版去掉。

## 运维命令（`kubectl -n atlas-system exec -i deploy/atlas-monitoring -- …`）

```bash
python -m atlas_monitoring migrate        # Pod 的 initContainer 也会跑
python -m atlas_monitoring rules          # 打印现在该写给 Prometheus 的规则文件，不写出去
python -m atlas_monitoring params list
```

## 测试

```bash
uv run pytest monitoring/services/monitoring/tests
make alerts-check                         # 用真的 promtool、amtool 检查内置规则、示例和消息模板（要 Docker）
```

都是单元测试。分析库、Prometheus、Alertmanager、K8s、消息服务都是进程内的替身，证明不了：查询在真的 StarRocks 上快不快、账号的权限和资源组是不是真的生效、三家群机器人收不收。
