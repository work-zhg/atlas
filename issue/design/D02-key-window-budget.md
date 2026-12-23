# D02 · API Key 的 5 小时 / 24 小时滚动额度和管理员硬上限，代码里没有

**严重程度**：高　**类型**：设计未实现


> **已处理（2026-12-22）**：决定先不做。滚动额度和管理员硬上限已从 C4 和设计稿中删除，时序图 `dynamic-window-quota.html` 一并删除。下面是处理前的记录，行号以提交 `212e865` 为准。

## 位置

- `c4-model/modelgateway/code-keys.html:489`
- `c4-model/modelgateway/container.html:148`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/db/models.py:201`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/gateway/admission.py:96`

## 不一致的地方

C4 有 15 张模型网关的图写到 `budget_5h`、`budget_24h` 或滚动窗口，另有专门的时序图 `dynamic-window-quota.html`；`model-gateway-design.html` 也有这项设计。

代码只有 `monthly_budget`、`rpm` 和有效期。`budget_5h`、`budget_24h`、`admin_budget_caps` 在全部代码里都搜不到。只有准入代码图的两个元素注明了「目标设计」。

## 影响

看图会以为已经能限制单日花费。实际上一把 Key 可以在一天内用完整月预算。

## 建议

确认是否仍要做。要做就排期，并在容器图、组件图上标「未实现」；不做就从这些图和设计稿里删掉。
