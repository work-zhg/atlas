# 20 · 模型规格选项在控制台和运营中心各写一份（已修）

> **已修**：思考能力的叫法统一成「可开可关 / 一直开着」，放在 `packages/model-params-ui`；思考力度的档位从 param-catalog 取。

**级别**：P3

## 位置

- `agent-platform/web/src/features/models/ModelForms.tsx:83`
- `agent-platform/web/src/features/models/ModelsPage.tsx:440`
- `opscenter/web/src/app/(console)/settings/models/page.tsx:95`
- `opscenter/web/src/app/(console)/settings/models/page.tsx:728`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/shared/params.py:53`

## 现状

思考强度 `low … max` 在后端、控制台、运营中心都写了。思考能力的名称不一致：控制台写「可开可关」「一直开着」，运营中心写「可开关」「总是思考」。

## 影响

加一档强度要改多处；同一能力在两个后台叫法不同。

## 建议

强度选项从已有的 `param-catalog` 接口取；名称放进共享包 `packages/model-params-ui`。

**成本**：小。回归两处模型表单。
