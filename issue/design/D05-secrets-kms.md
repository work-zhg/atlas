# D05 · 机密已改交 KMS 加密，模型平台和 MCP 网关的图没有更新（已修）

> **已修**：模型平台、MCP 网关的上下文图、容器图、组件图加上 KMS 和调用关系；代码图、时序图、整体设计里的本地加密说法改成 KMS，写明 KMS 用不了时影响什么

**严重程度**：高　**类型**：文档过期

## 位置

- `c4-model/modelgateway/container.html:136`
- `c4-model/mcpgateway/container.html:114`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/kms.py:4`
- `agent-platform/services/mcpgateway/src/atlas_mcpgateway/db/models.py:109`

## 不一致的地方

提交 `1105481`（12-01）起，账号密钥、客户端 Key、上游凭据都由 KMS 加密。图上仍是：

- 模型平台：「信封加密」「主密钥」「`SecretCipher`」，容器图上没有 KMS。
- MCP 网关：「上游凭据和 Key 原文也在这里」。

表结构也缺列：`gw_account.secret_kms`、`gw_api_key.secret_kms`、`mcp_api_key` 的 `secret_digest`、`secret_tail`、`secret_kms`。旧的本地加密代码还在，只用于迁移。

## 影响

安全评审会得出错误结论（以为 MCP 网关明文存 Key）。图上也看不出这两个系统依赖 KMS：KMS 不可用时会影响取密钥。

## 建议

两个系统的上下文图、容器图加上 KMS 及其调用关系，改写加密说明和表结构；部署图去掉主密钥。
