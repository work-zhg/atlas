# 11 · 手机端复制了 chat-ui 的文案表（已修）

> **已修**：和 03 一起：审批模式、MCP 定义变化、反馈原因几张表都挪到 packages/chat-ui/src/lib/labels.ts，两端共用。

**级别**：P2

## 位置

- `agent-platform/mobile/src/features/chat/cards.tsx:668`
- `agent-platform/mobile/src/features/chat/pickers.tsx:20`
- `agent-platform/mobile/src/features/chat/pickers.tsx:273`
- `packages/chat-ui/src/chat/MessageStream.tsx:189`
- `packages/chat-ui/src/chat/ModePicker.tsx:13`
- `packages/chat-ui/src/chat/MessageActions.tsx:17`

## 现状

手机端已经依赖 `@atlas/chat-ui`，并共用其中的数据和事件逻辑；但 MCP 定义变化、审批模式、反馈原因几张表写在网页组件里，手机只好另抄一份。目前内容一致。

## 影响

加一种审批模式或提示类型时要改两处，漏改后手机显示英文编码。

## 建议

把这些纯文案表移到 `packages/chat-ui/src/lib/`（不依赖 DOM），两端引用。与 03 一起做。

**成本**：小。看一遍两端对话页。
