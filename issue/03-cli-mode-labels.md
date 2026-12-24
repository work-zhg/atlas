# 03 · CLI 权限模式的名称在不同页面不一样（已修）

> **已修**：名称只留一份 packages/chat-ui/src/lib/labels.ts：对话、手机、编辑器、设备页都从这里取，统一成「自动 / 接受编辑 / 手动 / 仅规划」；连接器单独安装，保留自己的一份，由它的测试和这里比对。

**级别**：P1

## 位置

- `packages/chat-ui/src/chat/MessageStream.tsx:260`
- `agent-platform/mobile/src/features/chat/cards.tsx:713`
- `agent-platform/web/src/features/editor/AgentStudio.tsx:73`
- `agent-platform/web/src/features/devices/DevicesPage.tsx:31`
- `agent-platform/device/connector/src/atlas_connect/config.py:23`

## 现状

同一组取值维护了 5 份：

| 取值 | 对话里（网页、手机） | 智能体编辑器、设备页、连接器 |
|---|---|---|
| `manual` | 手动确认 | 手动 |
| `accept_edits` | 自动接受编辑 | 接受编辑 |
| `auto` | Auto | 自动 |
| `plan` | 仅规划 | 仅规划 |

## 影响

管理员在编辑器里选「接受编辑」，用户在对话里看到「自动接受编辑」；「自动」显示成「Auto」。这组选项决定命令执行前问不问人，名称不一致容易误解。以后加模式要改 5 处。

## 建议

在 `packages/chat-ui/src/lib/events.ts` 定义一份 `CLI_MODE_LABEL`（与已有的 `APPROVAL_MODE_LABEL` 放在一起），网页和手机都引用。连接器是独立安装的 Python 包，保留自己的一份，用测试比对两边取值。

**成本**：小。看一遍对话、编辑器、设备页的显示。
