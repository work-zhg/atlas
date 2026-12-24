# 07 · 平台服务用途与客户端 Key 编码的对应关系写在前端（已修）

> **已修**：`PURPOSES` 改成「用途 → 名称、默认 Key 编码、没配时怎么降级」，`/v1/service-models` 一起返回；前端两张表删除。

**级别**：P2

## 位置

- `agent-platform/web/src/features/settings/ServiceModelsCard.tsx:20`
- `agent-platform/services/agent/src/atlas_agent/services/service_models.py:59`

## 现状

用途清单在后端 `PURPOSES`；「用途 → Key 编码」（`title → session-title` 等）和「没配会怎样」的说明只在前端。注释说与 `deploy/server/model-cutover.sh` 一致，但仓库里已经没有这个脚本，对应关系现在只剩前端这一份。

## 影响

后端新增一种用途时，页面拿用途名直接当 Key 编码（`?? row.purpose`），例如 `foo_bar` 不会转成 `foo-bar`，很可能查不到 Key，管理员配不上模型；说明也是空的。

## 建议

把编码和说明并入后端的 `PURPOSES`（用途 → 名称、默认 Key 编码、未配置的后果），由 `/v1/service-models` 返回，前端删掉两张表。

**成本**：小。回归企业设置里的服务模型配置。
