# 在对话里建告警、建流程、建报表：验证发现的问题（2027-01-01）

基于提交 `e53ac773`，在线上环境用真实模型 `deepseek-v4.1-flash-1214` 走了一遍。

## 结论

三件事都走得通：

- **告警**：SQL 和 PromQL 两种规则，从一句话建草稿，到修改、发布、触发、钉钉送达。
- **流程**：从一段话建模板，到修改、发布、建项目配人、发起。
- **报表**：直接问一个数，从一句话建看板，到修改、发布；没有权限的人看不到数，也改不了别人的看板。

共 16 条问题，都还没修：P1 3 条、P2 7 条、P3 6 条。

建议顺序：

1. **V01** 改一个参数就行，不改的话「通用助手」启用不了 TeamFlow 和报表看板。
2. **V10** 会把增长说成下降，页面上的看板也受影响。
3. **V06** 会让智能体得出错的结论，改动也小。
4. **V12、V16** 先改数据集的公式和说明，不用改代码。
5. **V03、V04、V07** 都要改技能，一起改、一起发布。

集成测试用例发现的问题不在这里，见 [infra-platform/itest/issues.md](../../infra-platform/itest/issues.md)。

## 级别

- **P1**：功能用不了，或者用户得到错的结论
- **P2**：功能能用，但会误导用户，或者结果和用户想的不一样
- **P3**：多走几步，或者提示不够清楚

## 问题一览

| # | 级别 | 主要位置 | 问题 |
|---|---|---|---|
| [V01](V01-skill-budget-too-small.md) | P1 | `agent-platform/services/agent/src/atlas_agent/settings.py:613` | 平台自带的四个技能就占掉技能介绍上限的四分之三，多启用几个就发布不了 |
| [V02](V02-permission-code-shown.md) | P2 | `teamflow/services/teamflow/src/atlas_teamflow/access/control.py:202` | 没有 TeamFlow 权限时，把操作码直接给用户看 |
| [V03](V03-staffing-differs-from-choice.md) | P2 | `teamflow/skill/package/SKILL.md:64` | 配的数字员工和用户选的方案不一样，没有指出来 |
| [V04](V04-required-file-missing.md) | P2 | `teamflow/skill/package/references/design-flow.md:72` | 第一步要看合同原文，建出来的模板却没有要求上传合同 |
| [V05](V05-agents-hidden-before-project.md) | P3 | `teamflow/services/teamflow/src/atlas_teamflow/outline/search.py:23` | 新项目建好之前，查不到有哪些数字员工可以选 |
| [V06](V06-host-instance-changes.md) | P1 | `deploy/local/observability/prometheus.yaml:62` | 服务器指标用 Pod IP 区分机器，重启一次就多出一台「新机器」 |
| [V07](V07-skill-files-of-other-agents.md) | P2 | `monitoring/skill/package/SKILL.md:23` | 智能体读到别的智能体的技能说明，把「没启用」说成「缺工具」 |
| [V08](V08-trial-without-conditions.md) | P3 | `monitoring/services/monitoring/src/atlas_monitoring/outline/rules.py:110` | 试运行没写触发条件，也会提示「请输入触发条件」 |
| [V09](V09-promql-ringing-delay.md) | P3 | `monitoring/services/monitoring/src/atlas_monitoring/outline/rules.py:284` | 监控指标的规则刚发布，「正在触发」是空的，没说明要等一会儿 |
| [V10](V10-compare-unequal-periods.md) | P1 | `report/services/report/src/atlas_report/query/compare.py:28` | 同比、环比拿没满的时间段去比满的，把增长说成下降 |
| [V11](V11-breaker-counts-parallel.md) | P2 | `agent-platform/libs/engine/src/atlas_engine/kernel/middleware/limits.py:155` | 同时发出的几次调用写错同一个参数，整个工具就被停用 |
| [V12](V12-user-count-includes-system.md) | P2 | `report/services/report/src/atlas_report/outline/names.py:51` | 「使用人数」把系统功能和未知也算成人 |
| [V13](V13-chat-tools-not-deployed.md) | P2 | `deploy/server/mcp-cutover.sh:34` | 部署 main 以后，对话要用的工具和技能没有一起上线 |
| [V14](V14-minute-limit-ignored.md) | P3 | `report/services/report/src/atlas_report/query/service.py:132` | 按分钟更新的数据，表格写了只取 30 行也不起作用 |
| [V15](V15-missing-days-skipped.md) | P3 | `report/web/src/lib/charts.ts:344` | 中间有几天没有数据，图上直接跳过，看不出来 |
| [V16](V16-stale-freshness-text.md) | P3 | 线上数据集的说明 | 数据集的说明还写着「每天凌晨更新到前一天」，实际每 5 分钟更新 |

## 没有验的

- 点「开始」以后，数字员工实际做得怎么样
- 要用户点确认的审批卡片
- 用数字员工身份运行的智能体
- 用英文对话
- 从流程市场拷贝模板（市场里还没有模板）
- SQL 规则的恢复通知（PromQL 规则的恢复通知已收到）
- 报表：设计稿要求的 20 段描述各跑 3 次、导出、手机上看
