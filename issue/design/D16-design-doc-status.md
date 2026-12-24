# D16 · 设计稿的「状态」没有更新（已修）

> **已修**：设计稿的状态统一成已实现 / 已被取代 / 未实施，并链到 C4 图。

**严重程度**：低　**类型**：文档过期

## 位置

- `agent-platform/doc/design/model-gateway-design.html:1`
- `agent-platform/doc/design/mcp-design.html:1`
- `agent-platform/doc/design/memory-design.html:1`
- `agent-platform/doc/design/tenant-isolation-design.html:1`

## 不一致的地方

模型网关、模型市场、租户隔离、自助注册、凭据、图表、知识集、本机 CLI、报表等功能都已有代码，设计稿仍写「方案设计，待评审」；MCP 和记忆写着「已实现、未部署」。

部分主题在 `agent-platform/doc/design/` 和 `c4-model/*/design-*.html` 各有一份，没说明以哪份为准。

## 影响

不知道哪份有效，容易照旧方案改代码。

## 建议

统一改成「已实现（日期、提交）/ 已被 X 取代 / 未实施」，并注明以 C4 目录下的整体设计为准。
