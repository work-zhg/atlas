# 跨副本通知组件（Redis 发布订阅）（2026-12-21）

> **状态（2026-12-22）：代码已全部改完，已合并 main（1e0df0c）并部署到日本服务器。**
>
> - Redis 层在 `infra-platform/libs/redis/src/atlas_redis/notices.py`；「提交后再发」「进企业上下文」在新的集成层小库 `infra-platform/libs/notices`。C4：`c4-model/infra-platform/code-notices.html`。
> - 四项范围都做了；没人用的 `CoalescedCache` 删掉。概设第 9、13 节已按本 issue 的范围改。
> - 验收里「两个进程连同一个 Redis」是用测试做的（同一进程里两份实例连真 Redis），没有在本机起两个真正的服务副本。

概设：`agent-platform/doc/design/pubsub-design.html`（待评审，未提交）。起因：Atlas、模型网关、TeamFlow 各自用 Redis 发布订阅写了一套，规矩不一（有的断线后不补、Atlas 的授权失效只订阅没人发），要收成一个组件，不再每个应用写一遍。

## 定下来的范围（12-21）

| # | 做不做 | 内容 |
|---|---|---|
| 1 | 做 | 组件本身 |
| 2 | 做 | 去掉 Atlas 里「授权变了」的接收（只订阅、没有任何地方发） |
| 3 | 做 | 现有三处迁到组件：Atlas 在线审批、模型网关配置失效、TeamFlow（流程推送 / 唤醒 / 团队变更） |
| 4 | 做 | demo 式排查 #7：Atlas 配置类缓存的跨副本失效，先在代码里支持 |
| — | **不做** | 用户中心发「授权变了」（用户中心不接 Redis）。收回权限、停用账号仍靠各系统授权缓存过期：Atlas `uc.authz_ttl_s` 默认 300 秒；知识库授权快照 30 秒、库级权限 10 秒；TeamFlow 30 秒；运营中心 30 秒 |
| — | 不做 | 分片发布订阅（等 Redis 上集群模式，横向扩展第三期） |

## 1. 组件本身

在公共库现有的 `PubSubHub`（`infra-platform/libs/redis/src/atlas_redis/pubsub.py`：单连接多路复用、断线重连、发重订阅哨兵）上收拢。要做到：

- **通知登记**：名字、归属系统、种类（失效 / 唤醒）、范围（全平台 / 企业）、带哪些编号字段、**兜底必填**（失效类：缓存最多留多久；唤醒类：多久自己回查一次）。频道名按 `atlas_redis.keyspace` 的命名规范生成。
- **一种通知一个频道**，进程内按编号路由；不按编号开频道，不用按前缀订阅（TeamFlow 现在的 `psubscribe tf:proc:*` 要改掉）。
- **发**：事务提交后统一发、回滚不发、同一事务里重复的只发一次；发失败只记一笔，不影响业务。
- **收**：应用只登记「收到怎么办」「补一次怎么办」；断线重连后、待处理队列满了，都调「补一次」（`PubSubHub` 现在队列满了是悄悄丢最旧的，要改）；一个处理出错不影响别的；按企业的通知处理时进入企业上下文。
- **唤醒的等待**：等某个编号，最多等多久，期间按兜底间隔自己回查；收到通知提前醒。
- **进程内版本**：不经过 Redis、行为一样，给单副本 / 测试用；测试里能模拟断线、积压。
- **指标**：按通知名统计发出、发送失败、收到、处理出错、补一次（原因：重连 / 积压）；订阅断开超过兜底时间告警。

**分层约束（详细设计时定具体放哪）**：`atlas_redis` 的 import 契约只准依赖 `atlas_redislock`，不能引 SQLAlchemy、FastAPI、`atlas_tenancy`（`pyproject.toml`「atlas_redis 只依赖 atlas_redislock，不认识业务服务与 Web/DB 框架」）。所以「事务提交后再发」「进企业上下文」放不进 `atlas_redis`，组件要分两层：Redis 层（在 `atlas_redis`）+ 集成层（依赖 SQLAlchemy / `atlas_tenancy`，单独一个小库）。

顺带：`atlas_redis/cache.py` 的 `CoalescedCache`（带广播失效，没有任何服务在用）改成基于组件，或者删掉。

## 2. 去掉 Atlas 的授权失效接收

- `agent-platform/services/agent/src/atlas_agent/auth/service.py`：`AUTHZ_INVALIDATE_CHANNEL`、`listen_invalidations`、`__all__` 里那一项、文件头「多副本时撤销经 Redis 广播（authz:invalidate）」那句（改成只靠 TTL）。
- `agent-platform/services/agent/src/atlas_agent/main.py:158`：lifespan 里启动它的那个任务。
- C4：`c4-model/infra-platform/design-redis.html` 图里的 `authz:invalidated` 标签；Atlas 的 C4 / 横向扩展设计稿里提到这条广播的地方一并改。

## 3. 现有三处迁到组件

| 用法 | 现在的位置 | 迁过去以后 |
|---|---|---|
| Atlas 在线审批（唤醒） | `atlas_agent/approval/channel.py` 的 `DecisionChannel`；`approval/service.py:146` 发；`deps.py`、`cli/runtime.py` 接线 | 用组件的「唤醒 + 等待」；结果仍以库为准、等待期间定时回库 |
| 模型网关配置失效（失效） | 发：`atlas_modelgateway/shared/sync.py`（`CONFIG_INVALIDATE_CHANNEL`）；收：`gateway/config.py:169` | 用组件；配置版本号每秒检查的兜底保留（登记时写成兜底） |
| TeamFlow 流程推送 / 唤醒 / 团队变更 | `atlas_teamflow/coord.py`（`RedisCoordinator` 自写订阅循环、`LocalCoordinator`、`nudge_after_commit` / `wake_after_commit` + `after_commit` 事件）；`api/flow.py:401` 订阅；`teams/service.py`、`collab/service.py` 发 | 三种各登记一条；提交后再发改用组件的；`LocalCoordinator` 换成组件的进程内版本；兜底：页面 15 秒、投递巡检 15 秒、团队缓存 30 秒 |

另外：模型网关 `shared/sync.py` 文件头提到的 `atlas:modelgw:sys:tenant:changed` 代码里没有，迁的时候把这句删掉。

## 4. demo #7：Atlas 配置类缓存的跨副本失效

- `atlas_agent/services/service_models.py`：系统功能用的模型（摘要、标题、自动模式判断器……），进程内缓存 60 秒；改配置（`:198`、`:206` 已在本进程 `pop`）时发失效通知，各副本清对应的「企业 × 用途」；兜底就是这 60 秒。
- 排查 Atlas 里其他「改了要让别的副本马上知道」的配置类缓存，一并登记。`ExpiringCache` 里的沙箱账户（2 秒）、MCP 网关访问权限、模型平台的 Key / 清单不在此列：它们不是本服务改的，上游变化本来就靠过期。

## 验收

- 组件单测：断线后补一次、积压满了补一次、回滚不发、同一事务去重、唤醒等待的兜底回查、进程内版本和 Redis 版本行为一致、处理出错互不影响。
- 迁完以后原有测试照过（Atlas 审批相关、模型网关、TeamFlow 32 个），`scripts/test-all.sh` 全过；import-linter 契约不破。
- 本机两个副本（或两个进程）连同一个 Redis：审批唤醒、TeamFlow 流程推送、系统功能模型改了以后另一个副本立刻生效；停一下 Redis 再起来，确认各处都「补了一次」。

## 备注

- 概设第 9 节（跨系统的通知）和第 13 节（分期）还按「用户中心发授权变更」写的，实现前按本 issue 的范围改。
- 详细设计（含 C4 代码图）在实现前出。
