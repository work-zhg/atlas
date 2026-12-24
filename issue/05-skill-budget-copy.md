# 05 · 技能描述总长上限在前端写死，后端却是可在线调整的参数（已修）

> **已修**：新增 `GET /v1/spec-limits`，编辑器按它返回的上限提示（技能描述总长、知识集个数、推荐问题条数）；前端的常量和重复的旧格式转换都删了。

**级别**：P2

## 位置

- `agent-platform/services/agent/src/atlas_agent/config.py:685`
- `agent-platform/web/src/features/editor/spec-defaults.ts:60`
- `agent-platform/web/src/features/editor/CatalogSections.tsx:186`

## 现状

后端是系统参数 `skill.index_budget_chars`（默认 2000），运营可以改。前端写死 `SKILL_INDEX_BUDGET = 2000`，注释写着与后端默认值一致。

同类：`KnowledgeSection.tsx:28` 的 `MAX_SETS = 10` 对应后端的 `MAX_KNOWLEDGE_SETS`。

## 影响

运营调大后，编辑器仍按 2000 标红；调小后，编辑器显示正常，保存却被拒。

## 建议

由编辑器已经会请求的接口（如工具或技能目录）返回当前上限，前端删掉常量。

**成本**：小。回归编辑器的技能和知识集两节。
