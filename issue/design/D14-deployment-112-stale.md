# D14 · 112 环境的部署图停在 11 月初（已修）

> **已修**：112 已停用，六张 deployment-112.html 删掉。日本环境的图等下次部署之后按实际更新。

**严重程度**：低　**类型**：文档过期

## 位置

- `c4-model/agent/deployment-112.html:1`
- `c4-model/mcpgateway/deployment-112.html:1`
- `c4-model/skill/deployment-112.html:1`
- `c4-model/memory/deployment-112.html:1`

## 不一致的地方

多数图注明了「按 11-03 / 11-04 的实际部署画」，内容包括 LiteLLM、`atlas-acp` 命名空间、nginx 校验登录。现在的清单里是 `atlas-cli`、自研模型网关和独立的 API 网关，还多了 KMS、代码仓库、报表、运营中心。

日本环境的图是 11-26 的，也没有后来的 KMS、代码仓库和报表。

## 影响

图上有日期，不算误导，但不能再用于运维。

## 建议

112 如果还在用，就重新核对后更新；不用了就删除。日本环境补上新服务。本次没有连接服务器，只和仓库里的清单对比。
