# D08 · 新企业的「默认技能」已改由 Atlas 安装，图上仍由技能应用负责（已修）

> **已修**：技能市场去掉「默认安装」；新企业的技能、MCP 服务画成 Atlas 的初始化项，顺序、依赖一起改。

**严重程度**：中　**类型**：文档过期

## 位置

- `c4-model/skill/code-market.html:51`
- `c4-model/opscenter/dynamic/dynamic-tenant-setup.html:39`
- `c4-model/opscenter/dynamic/dynamic-tenant-signup.html:218`
- `agent-platform/services/skill/src/atlas_skill/api/ops.py:12`
- `agent-platform/services/agent/src/atlas_agent/ops/setup.py:740`

## 不一致的地方

迁移 `c0007` 删除了 `market_skill.install_by_default`，代码注明「用户 12-09 定：只在一处配置」。现在由 Atlas 的初始化项 `SkillsItem` 决定装哪些；另外还多了 `McpServicesItem`。

技能、运营中心、运营接口库的图仍写技能市场可以「标默认安装」、开通时技能应用自己装，示例里还有 `install_defaults`。

## 影响

运营人员会去技能市场找一个不存在的开关；开通失败时会查错系统。

## 建议

更新 `skill/code-market.html`、技能的组件图和领域总览图，以及运营中心的 `code-setup`、`code-signup`、`code-tenants` 和相关时序图；补上 MCP 初始化项。
