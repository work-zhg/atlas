# 审查规则（本项目）

通用的流程、定级和输出格式在 [skills/code-design-review/SKILL.md](../../skills/code-design-review/SKILL.md)，这里只写本项目特有的。两边不一致时以这里为准。

CI 已经查的（格式、依赖方向、循环里逐个调用、配置文件、C4 图和代码一致、空库迁移和模型一致、类型和覆盖率只许变好）不用人再查，审查只看需要判断的部分。

## 审查规则

### 变化点

这些地方预期会继续加，新需求应该落在「扩展落点」，不该到处加 `if`。

| 变化点 | 现在 | 预期 | 扩展落点 |
|---|---|---|---|
| 模型供应商 | OpenAI、DeepSeek 等方言 | 会加新供应商、新参数 | [provider/dialects.py](../../agent-platform/services/modelgateway/src/atlas_modelgateway/provider/dialects.py) 的 `DIALECTS` |
| 模型接口格式 | 几种格式互转 | 会加新格式 | [gateway/format/](../../agent-platform/services/modelgateway/src/atlas_modelgateway/gateway/format/) 的 `FormatCodec` |
| MCP 上游 | MCP、REST、gRPC | 会加新协议 | [upstream/base.py](../../agent-platform/services/mcpgateway/src/atlas_mcpgateway/upstream/base.py) 的 `Upstream` |
| CLI 智能体的类型 | 只有 Claude Code | 会加别的 CLI | [cli_adapters.py](../../agent-platform/services/agent/src/atlas_agent/domain/cli_adapters.py) 的 `CliAdapter`，登记进 `_ADAPTERS` |
| 智能体凭据类型 | SSH 密钥、令牌、口令、环境变量、文件 | 会加新类型 | [kinds/rules.py](../../agent-platform/services/agent/src/atlas_agent/credentials/kinds/rules.py) 的 `RULES` |
| 代码托管平台 | GitLab、GitHub、Gitea | 会加新平台 | [instances/adapters/](../../coderepo/services/coderepo/src/atlas_coderepo/instances/adapters/) 实现 `CodeHost`，在 `factory.py` 里接上 |
| 报表能连的分析库 | PostgreSQL、Doris、StarRocks | 会加新库 | [connections/dialects/](../../report/services/report/src/atlas_report/connections/dialects/) 的 `Dialect` |
| 数据平台的主题 | 模型用量 | 会加智能体运行、知识库、流程 | 业务服务的 `exports.py` + [topics/](../../dataplatform/services/dataplatform/src/atlas_dataplatform/topics/) 里的 SQL |
| 数据检查 | 行数、主键、总额对账等 | 会加新检查 | [release/checks.py](../../dataplatform/services/dataplatform/src/atlas_dataplatform/release/checks.py) 的 `Check` |
| 接入运营中心的系统 | 十来个 | 每个新服务都会接 | [systems.py](../../opscenter/services/opscenter/src/atlas_opscenter/systems.py) 的 `SYSTEMS` |
| 新企业的默认内容 | 技能、MCP、通用助手 | 会加别的 | Agent 服务的系统参数 + 初始化项，由它去调各服务；下游服务不加「开通时默认」开关 |
| 部署规模 | 单台机器 | 多副本、多机器 | 状态放库和 Redis；进程内不留只有自己知道的状态 |

### 架构约束

- 业务服务之间只经 HTTP，不互相 import，也不读对方的库。数据平台例外：它只读各服务的导出视图。
- `api/` → 领域 → `db/` 单向依赖；公共库不认识业务。
- 模型只经模型网关，MCP 只经 MCP 网关，上游的凭据只在网关里；所有口令、令牌在库里只存 KMS 密文。
- **业务应用和 Agent 平台低耦合**：应用只在「开一次运行」时经自己的服务，读对话、事件流、审批由前端直连 Agent 平台；平台只管数据权限；对外事件是「会话在等人」这样的业务事件，不是内部执行事件。
- **底层服务不认识上层**：被几个系统共用的服务（消息、KMS、模型网关），表里存了上层对象的编号、代码里按「是哪个系统」分支、直接调某一个上层系统的业务接口，都算依赖反了。import 查不出来，要靠人看。
- 人的权限只问用户中心；API Key 的范围归发 Key 的系统，绑定的人停用了 Key 就不能用。知识库的权限只到库（公有、私有），不做文档级的可见范围；要分开授权就拆成不同的库。
- 服务都跑在 K8s 的 Pod 里，只有 API 网关在宿主机上。

### 追加规则

设计：

- **按业界通用的方案设计，不按「现在的量够用」压缩**。先说业界怎么做，再选主流引擎，范围只分「当前做」和「以后做」，不分期；代价照实写，但不拿它当降级的理由。
- 同时查过度设计：没有出现在上面「变化点」里、也没有明确需求的扩展点，不要预留。
- 会长时间跑的、要等人的，不许设到点结束的超时；进程重启、断线以后怎么接着跑，设计里要写清楚。
- 新的表、接口、页面，先问数据涨到一千倍会怎样。
- 方案和原型对照 [design-docs.md](design-docs.md) 的「动笔前先答这几问」，逐条过；方案、原型、C4 图互相对不上的算问题。
- 页面和原型对照 [frontend.md](frontend.md) 的「会变多的东西不写死」「界面文字」：再接一个系统、渠道、类型要改页面的，表头和按钮用口语或问句的，都算问题。

代码：

- 逐个调用、列表不分页，一律按阻断处理。写了 `# 逐个：` 的，看理由成不成立。
- 同一条规则在两处各写一份（前端和后端、两个服务之间）算问题，除非有测试把两边对起来：一行能写完的常量加进 [test_mirrored_constants.py](../../scripts/tests/test_mirrored_constants.py)，成套的规则两边跑同一份用例（如 [report/testdata/](../../report/testdata/)）。
- 新加的请求头、环境变量、系统参数，对照 [backend.md](backend.md) 的「接口」「配置」。
- 新表看三样：有没有 `xxx_uuid`、有没有 `TenantOwned`、删企业的 `purge_order` 里有没有它。
- 迁移看能不能和上一版代码同时跑。
- 原生 SQL 和 SQLAlchemy Core 语句：企业过滤是不是真的生效了。
- 错误提示看用户读了能不能知道下一步做什么。
- 给用户看的文字：有没有直接写在代码里的，有没有在中途变成普通字符串的（`str(exc)`、切片、`join`、f-string），英文说得通不通、和同一个词在别处的叫法一不一样。`make i18n` 只查 key 对不对得上，查不出这些。
- 凭字符串前缀、子串、特殊值判断含义的，要求改成字段或枚举。
- 新写的注释，除了 [backend.md](backend.md)「写法」里允许的两种，都要求删掉。通用规则里的「注释说明为什么」在本项目不适用。

测试：

- 单元测试用的是替身，不执行 SQL。改了锁、并发、视图、复杂 SQL 的，要问在真的库上验过没有；迁移 CI 只在空库上跑，要问有存量数据时验过没有。
- 跨企业隔离、权限拒绝要有用例，不能只测成功的路径。

### 例外

| 通用规则 | 本项目 |
|---|---|
| 内网服务之间要互相认证 | 不做：内网按请求头里的身份互信，边界在 API 网关。运营接口（`/ops/v1`）例外，要签名 |
| 外部调用要设总超时 | 智能体运行、工具调用、等审批不设；普通接口之间的调用照常设 |
| `kernel/` 的代码风格 | 继承来的代码，不为风格大改，只查真的错误 |
