# D10 · 记忆服务的作用域管理已移到运营接口，图上还是旧接口和旧命令（已修）

> **已修**：记忆的作用域管理画到运营接口 /ops/v1/scopes，去掉 memory_scope:manage 和 register-uc。

**严重程度**：中　**类型**：文档过期

## 位置

- `c4-model/memory/code-access.html:294`
- `c4-model/memory/component-api.html:91`
- `c4-model/memory/container.html:24`
- `agent-platform/services/memory/src/atlas_memory/api/scopes.py:5`

## 不一致的地方

图上是 `POST、PATCH /v1/admin/scopes`，要 `memory_scope:manage`；代码是 `/ops/v1/scopes`，只认运营中心的签名，操作码已取消。

图上的 `register-uc` 命令和 `deploy/server/register.sh` 都已不存在。技能、MCP 网关的部署图也引用了它们。

## 影响

权限模型画错了：图上企业管理员能改作用域，实际不能。

## 建议

按代码更新记忆服务的上下文图、容器图、组件图、代码图和登记时序图。
