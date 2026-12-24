# D11 · 租户设置和容量的图与代码对不上（已修）

> **已修**：默认智能体接口、instruction 表都和代码一致了；表结构以后由 CI 核对。

**严重程度**：中　**类型**：两边都有


> **部分处理（2026-12-22）**：决定不定时重算。`code-capacity.html` 已改成按需现算，列名改为 `measured_at`，并注明已实现的部分。默认智能体接口和 `instruction` 表两项还没改。下面是处理前的记录，行号以提交 `212e865` 为准。

## 位置

- `c4-model/agent/code-tenant-settings.html:50`
- `c4-model/agent/code-tenant-settings.html:442`
- `c4-model/agent/code-capacity.html:33`
- `c4-model/agent/code-capacity.html:272`
- `agent-platform/services/agent/src/atlas_agent/db/models.py:1349`
- `agent-platform/services/agent/src/atlas_agent/api/v1/agents.py:115`

## 不一致的地方

- 默认智能体：图上是 `PUT /v1/tenant-settings/default-agent`，代码是 `PUT /v1/agents/default`。
- `instruction` 表：图上有 `instruction_uuid`、`owner_uuid`；代码用 `owner_id` 字符串，没有逻辑主键。
- 容量：图上写「代码里还没有」，其实已经实现（`capacity.py`、`ops/capacity.py`）。
- 存储用量：图上有每天按实际大小重算的 `StorageReconciler`；代码没有这个任务，只在上传、打开工作空间时刷新，列名也不同（`reconciled_at` / `measured_at`）。

## 影响

沙箱里直接写的文件，要等这个人下次上传或打开工作空间才计入用量，份额统计会偏旧。

## 建议

前三项改图。存储重算需要决定：补一个定时任务，或在图上写明「按需刷新」。
