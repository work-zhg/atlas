# 存量排查（2026-12-22）

基于提交 `212e865`，规则为 `skills/code-design-review`（存量排查模式），重点是 demo 式代码。

## 结论

整体水平较高：生产代码没有引用 `demo/`，没有发现假数据或占位实现，多数循环调用和不分页列表都写了理由。共 20 条问题：P1 4 条、P2 10 条、P3 6 条。

问题集中在四类：

- **同一份信息前后端或多端各写一份**：03、04、05、07、09、11、15、20
- **基础能力各服务、各应用各写一套**：02、08、16
- **该配置的写进了代码，或只支持眼前一种**：06、10、14、17、18、19
- **可靠性与数据量**：01、12、13

建议顺序：

1. **01** 可能丢用户文件，改动也小，应最先修。
2. **02** 先单独修正「未开通」的错误提示，再安排抽共享库。
3. **03、04** 用户已经能看到，改动小。
4. **14** 涉及入库格式，越晚改越贵。

设计文档、C4 与代码的一致性核对见 [design/README.md](design/README.md)。

在对话里建告警、建流程、建报表时发现的问题（2027-01-01）见 [chat-verify/README.md](chat-verify/README.md)。

## 级别

- **P1**：已经出现不一致、错误或故障
- **P2**：下一次常见变化就要改代码发版，或者会出错
- **P3**：有对应需求时再改，或是有意的取舍

## 问题一览

| # | 级别 | 主要位置 | 问题 |
|---|---|---|---|
| [01](01-storage-error-as-missing.md) | P1 | `agent-platform/services/agent/src/atlas_agent/providers/filesystem/user_files.py:100` | 对象存储出错被当成「文件不存在」，移动文件时会覆盖已有文件（已修）|
| [02](02-usercenter-client-copies.md) | P1 | `agent-platform/services/agent/src/atlas_agent/auth/uc.py:58` | 用户中心客户端有 9 份实现，错误处理已经不一致（已修）|
| [03](03-cli-mode-labels.md) | P1 | `packages/chat-ui/src/chat/MessageStream.tsx:260` | CLI 权限模式的名称在不同页面不一样（已修）|
| [04](04-audit-label-missing.md) | P1 | `opscenter/services/opscenter/src/atlas_opscenter/signup.py:529` | 运营审计缺少「自助注册设置」的名称和分类（已修）|
| [05](05-skill-budget-copy.md) | P2 | `agent-platform/services/agent/src/atlas_agent/config.py:685` | 技能描述总长上限在前端写死，后端却是可在线调整的参数（已修）|
| [06](06-cli-type-hardcoded.md) | P2 | `agent-platform/services/agent/src/atlas_agent/cli/capabilities.py:260` | CLI 类型看似可配置，实际只支持 Claude Code，其他类型会静默拿不到模型（已修）|
| [07](07-service-model-codes.md) | P2 | `agent-platform/web/src/features/settings/ServiceModelsCard.tsx:20` | 平台服务用途与客户端 Key 编码的对应关系写在前端（已修）|
| [08](08-web-foundation-copies.md) | P2 | `coderepo/web/src/lib/api.ts:44` | 各前端应用各有一份请求与登录刷新、图标、级别和配色（已修）|
| [09](09-prompt-preview-copy.md) | P2 | `agent-platform/services/agent/src/atlas_agent/providers/knowledge.py:284` | 「智能体看到的提示词」预览是前端另写的一份，与真实内容有出入（已修）|
| [10](10-home-quick-prompts.md) | P2 | `agent-platform/web/src/features/home/HomePage.tsx:43` | 首页快捷问题写死在代码里，网页和手机各一份（已修）|
| [11](11-mobile-table-copies.md) | P2 | `agent-platform/mobile/src/features/chat/cards.tsx:668` | 手机端复制了 chat-ui 的文案表（已修）|
| [12](12-unpaged-lists.md) | P2 | `agent-platform/services/agent/src/atlas_agent/repositories/agent.py:99` | 几个会增长的列表一次返回全部，也没有注明理由（已修）|
| [13](13-metering-tasks-untracked.md) | P2 | `agent-platform/services/modelgateway/src/atlas_modelgateway/gateway/invocation.py:636` | 模型网关的扣费和释放并发格任务没有保存引用（已修）|
| [14](14-feedback-reason-text.md) | P2 | `packages/chat-ui/src/chat/MessageActions.tsx:17` | 反馈原因直接存中文文案（已修）|
| [15](15-rules-in-two-languages.md) | P3 | `teamflow/web/src/lib/structure.ts:2` | 同一套业务规则在前后端各实现一遍（已修）|
| [16](16-db-types-copies.md) | P3 | `agent-platform/services/mcpgateway/src/atlas_mcpgateway/db/types.py:1` | 数据库列类型和 UUIDv7 在各服务重复实现（已修）|
| [17](17-kms-default-url.md) | P3 | `coderepo/services/coderepo/src/atlas_coderepo/settings.py:93` | 同一个 KMS 地址参数，各服务的默认值不同（已修）|
| [18](18-company-server-default.md) | P3 | `agent-platform/mobile/src/lib/session.tsx:30` | 手机端默认服务器写死为公司线上地址（已修）|
| [19](19-string-guessing.md) | P3 | `report/services/report/src/atlas_report/datasets/service.py:446` | 几处靠字符串内容推断含义（已修）|
| [20](20-model-options-copy.md) | P3 | `agent-platform/web/src/features/models/ModelForms.tsx:83` | 模型规格选项在控制台和运营中心各写一份（已修）|

## 补记（2027-01-01）

写[替换 LangChain 的设计](../agent-platform/doc/design/engine-loop-design.html)时发现的，基于提交 `e53ac773`，都还没修。建议先查 23 的线上登记，再修 22（改动小），然后是 21。

| # | 级别 | 主要位置 | 问题 |
|---|---|---|---|
| [21](21-history-changes-between-turns.md) | P1 | `agent-platform/libs/engine/src/atlas_engine/runtime/runner.py:342` | 并行工具的结果顺序、移到文件里的内容，到下一轮会变样，缓存命中不了 |
| [22](22-tool-error-fails-run.md) | P1 | `agent-platform/libs/engine/src/atlas_engine/runtime/tools.py:26` | 工具抛出没料到的错，整次运行失败，还报成「模型不可用」 |
| [23](23-claude-5x-thinking-rules.md) | P2 | `agent-platform/services/modelgateway/src/atlas_modelgateway/migrations/versions/m0007_param_registry.py:58` | Claude 5.5、5.6 沿用了 Claude 5 的参数登记，请求可能被拒绝 |

## 怎么查的

- **范围**：各服务、共享库、bridge、浏览器守护、连接器、网页和手机端的源码，共 1455 个文件、约 24.7 万行。
- **排除**：测试、迁移脚本、`demo/`、`bench/`、`deploy/`、`scripts/`、生成的类型。
- **方法**：按技能规定的模式搜索，再打开上下文核实；另用脚本找循环里的间接调用、跨文件重复、无分页接口、被吞的异常和长分支。
- **这不是逐文件审查**：搜不到固定模式的业务逻辑、并发和权限问题可能漏掉。
- **项目规则**：仓库里没有 CLAUDE.md 或 AGENTS.md，因此没有变化点清单。
- **验证**：01 用真实方法体加内存版 S3 复现；`scripts/check_conventions.py` 通过。其余依据是读代码，没有启动服务，也没有运行测试套件。

## 查过、不算问题的

| 看到的 | 为什么不算 |
|---|---|
| 各服务配置里的 `127.0.0.1`、`localhost` | 本机开发默认值，部署时可覆盖 |
| 模型平台里的供应商地址表 | 集中登记的预置数据，账号上可以改 |
| 循环里逐个调用（建沙箱、装技能、代码平台加成员等） | 已写明「逐个：理由」，多为对方没有批量接口或需要各自的事务 |
| TeamFlow 的项目、模板、待办，以及 MCP 服务列表不分页 | 已写明数量级和理由 |
| 检索门槛、新企业模型偏好里的模型名 | 是运营可改的参数；偏好的模型不可用时会选其他公有模型 |
| 模块级缓存 | 多数经统一的 `ExpiringCache`，并有跨副本通知 |
| KMS 的操作、结果名称，报表的失败代码，运营中心的能力表 | 与后端逐项比对，或有合理兜底 |
| 模型网关每个副本都定时建分区 | 用的是 `IF NOT EXISTS`，重复执行无害 |
| 文档解析、遥测里接住全部异常 | 有意降级，不影响主流程 |
