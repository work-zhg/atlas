# @atlas/mcp-forms-ui

MCP 服务的表单零件，Atlas「接入服务 / 改连接 / 添加接口」和运营中心「新企业的 MCP 服务」共用：

- `ConnectionFields`：连接（MCP 地址与传输、REST 的 Base URL 与接口定义来源、gRPC 地址与方法发现）。
- `CredentialFields`：上游凭据；修改时传 `saved`，类型没变、值留空 = 沿用原来的。
- `IdentityCheckbox`：把调用者身份传给服务。
- `RestMappingFields`：手工定义的 REST 接口映射（Method、路径、参数、结果）。
- 类型和取值（`GwKind`、`GW_CREDENTIAL_TYPES`……）跟 MCP 网关的接口、登记文件（`deploy/server/mcp-*.yaml`）一致。

不带样式依赖（只用 antd 和内联样式），没有 Atlas 样式表的应用也能直接用。以源码形式被消费方转译（`transpilePackages`）。
