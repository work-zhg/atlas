# D25 · 多个服务的图上有仓储类，代码里没有

**严重程度**：低　**类型**：目标未实现（结构）

**处理（2026-12-23，分支 `refactor/align-c4`，未提交）**：表里列的仓储都已建，服务改为经仓储读写；`ProcessService` 的推进规则拆成 `process/advancer.py`，有单独的测试。
- 模型市场里还有几处直接查 `GwApiKey` 和 `delete`、`flush`，没有收进仓储。

## 位置

- `c4-model/teamflow/code-process.html`
- `c4-model/opscenter/code-signup.html`
- `c4-model/kms/code-material.html`
- `c4-model/modelgateway/code-market.html`
- `teamflow/services/teamflow/src/atlas_teamflow/process/service.py:141`
- `opscenter/services/opscenter/src/atlas_opscenter/signup.py:316`

## 目标和现状

图上由仓储负责读写数据库，服务只管业务规则。下面这些仓储在代码里没有，SQL 直接写在服务类里：

| 服务 | 没有的仓储 |
|---|---|
| TeamFlow | 流程、项目、模板、团队、空间、会话、待办、市场，共 8 个，一个都没有 |
| 运营中心 | 注册、租户操作、审计 |
| KMS | 授权、材料、审计（密钥的有） |
| 模型平台 | 市场 |
| MCP 网关 | API Key（服务目录的有） |
| 报表 | 看板（数据集、分析库的有） |
| Agent 平台 | 容量、应用工作空间、租户指令、系统功能模型等 |

记忆和知识库另见 D23、D24。代码仓库服务和图一致，可以当样板。

最明显的是 TeamFlow 的 `ProcessService`：1191 行、56 个方法，状态推进、评审、查询都在里面；图上单独画的 `Advancer`（推进规则）也没有拆出来。

## 影响

多数服务不大，影响有限。`ProcessService` 是例外：流程推进是 TeamFlow 的核心，规则和查询混在一起，难以单独测试。

## 建议

只拆 `ProcessService`，把推进规则独立出来。其余不建议为了对上图而加一层，把图改成现状更划算。
