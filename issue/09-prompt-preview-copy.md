# 09 · 「智能体看到的提示词」预览是前端另写的一份，与真实内容有出入（已修）

> **已修**：新增 `POST /v1/knowledge-sets/catalog-preview`，和对话时走同一段渲染（CLI 用它自己的工具名）；前端两份删除，知识集设置页停手 0.4 秒后刷新预览。

**级别**：P2

## 位置

- `agent-platform/services/agent/src/atlas_agent/providers/knowledge.py:284`
- `agent-platform/web/src/features/editor/KnowledgeSection.tsx:55`
- `agent-platform/web/src/features/knowledge/SetPage.tsx:247`

## 现状

服务端生成知识目录提示词，前端为了预览又写了两份。现在已有的差异：

- 服务端把库名截到 40 字，前端不截；库名最多可以填 255 字。
- 重名的知识集，服务端会加 id 后缀，前端不加。
- CLI 智能体使用的工具名由服务端传入，前端写死 `knowledge_search`、`knowledge_list`。

## 影响

作者按预览调整介绍，看到的却不是模型真正收到的内容。服务端改了提示词，预览不会跟着变。

## 建议

增加预览接口，直接调用服务端的 `catalog()` 返回文本，前端只负责显示。

**成本**：小。回归编辑器和知识集设置里的预览。
