# D27 · 图上仍有「自动检索」，代码已经明确不做

**严重程度**：中　**类型**：文档过期

**处理（2026-12-23，分支 `refactor/align-c4`，未提交）**：按决定改图，不改代码：去掉 `AutoRetrieval` 和 `auto` 模式，补上知识集目录和 `knowledge_list`。上线环境有没有 `mode = auto` 的旧配置还没查。

## 位置

- `c4-model/agent/tools/code-tools-knowledge.html:87`
- `c4-model/agent/tools/code-tools.html`
- `agent-platform/services/agent/src/atlas_agent/providers/knowledge.py:11`
- `agent-platform/services/agent/src/atlas_agent/schemas/agent.py:252`

## 目标和现状

图上原生智能体有两种方式：`tool` 模式由模型调用 `knowledge_search`；`auto` 模式每轮先用提问检索，再把资料并入输入（`AutoRetrieval`）。工具的参数只有查询语句。

代码按后来的 `knowledge-set-design.html` 实现：查不查、查哪里由模型决定，平台不自动检索。旧配置里的 `mode` 只读入、不起作用。工具也变成两个：`knowledge_list` 和 `knowledge_search`，后者可以按名称指定知识集和库。

## 影响

看图的人会以为还能配置自动检索。如果有智能体以前配的是 `auto`，现在会变成由模型决定查不查，配置界面和图都没有说明这一点；是否真有这样的旧配置没有核对。

## 建议

按 `knowledge-set-design.html` 重画这张图：去掉 `AutoRetrieval` 和 `auto` 模式，加上知识集目录和 `knowledge_list`。上线环境查一下有没有 `mode = auto` 的旧配置。
