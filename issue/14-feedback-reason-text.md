# 14 · 反馈原因直接存中文文案（已修）

> **已修**：存编码（inaccurate / misunderstood / verbose / wrong_action / other），后端校验；迁移 0060 换掉存量，对不上的保留原文。已经装在手机上的旧 App 提交的中文仍收，按编码存。

**级别**：P2

## 位置

- `packages/chat-ui/src/chat/MessageActions.tsx:17`
- `agent-platform/mobile/src/features/chat/pickers.tsx:273`
- `agent-platform/services/agent/src/atlas_agent/schemas/thread.py:231`
- `agent-platform/services/agent/src/atlas_agent/db/models.py:473`

## 现状

界面的固定选项（「内容不准确」等）原样提交并入库。后端是 `list[str]`，不校验取值。

## 影响

改一个字，历史数据就分成两类，统计对不上；界面支持其他语言时，同一原因会存成多种文字。这属于持久化格式，数据越多越难改。

## 建议

后端定义枚举（`inaccurate`、`misunderstood`、`verbose`、`wrong_action`、`other`）并校验，前端只负责显示名称；迁移时把现有中文映射过去，认不出的保留原文。

**成本**：小到中。含一次数据迁移。
