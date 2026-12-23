# D09 · 模型平台的接口拆分和 Key 接口没有按图实现

**严重程度**：中　**类型**：设计未实现

**处理（2026-12-23，分支 `refactor/align-c4`，未提交）**：接口已按图改。
- `api/admin.py` 拆成 `accounts.py`、`models.py`、`keys.py`、`calls.py`；客户端 Key 走 `/api/v1/keys/clients/{type}/{code}`，运营端改市场模型用 `PATCH`。
- 旧的 `/internal/client-keys`、`/internal/models` 只剩转发，Agent 平台和知识库都升级后删掉 `api/internal.py`。上线时模型平台要先升级。
- `kind` 列**没有加**：迁移 m0007 特意去掉了它、改用 `interfaces`，图已改。

## 位置

- `c4-model/modelgateway/dynamic/dynamic-agent-key.html:122`
- `c4-model/modelgateway/dynamic/dynamic-agent-key.html:180`
- `c4-model/modelgateway/code-catalog.html:388`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/api/internal.py:3`
- `c4-model/modelgateway/dynamic/dynamic-market-ops.html:125`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/api/market.py:355`

## 不一致的地方

- 图上客户端 Key 走 `/api/v1/keys/clients/{type}/{code}`；代码是 `/internal/client-keys`。
- 图上接口拆成 `keys.py`、`models.py`、`accounts.py`、`calls.py`；代码仍集中在 `api/admin.py` 和 `api/internal.py`。代码图注明了「待收口」，时序图却当成已有接口。
- 图上运营端改市场模型用 `PATCH`；代码是 `PUT`。
- 图上模型有 `kind` 列；代码没有这一列，改用能力里的 `interfaces`（对话 / 向量 / 重排）。

## 影响

对接方按时序图写代码会收到 404 或 405。

## 建议

现在的 `/internal` 边界清楚，建议保留，把图改成现状；确实要合并再单独立项。`PATCH` 和 `kind` 直接按代码改图。
