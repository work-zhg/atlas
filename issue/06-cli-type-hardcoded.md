# 06 · CLI 类型看似可配置，实际只支持 Claude Code，其他类型会静默拿不到模型（已修）

> **已修**：每种 CLI 登记一个 CliAdapter（配置目录、Key、模型接入各用哪个环境变量），会话 Pod 按类型取；没登记的类型保存智能体时就拒绝。本机连接器 device/connector/session.py 的模型变量目前也只有 Claude Code 一种，接第二种 CLI 时要一起加。

**级别**：P2

## 位置

- `agent-platform/services/agent/src/atlas_agent/cli/capabilities.py:260`
- `agent-platform/services/agent/src/atlas_agent/config.py:501`
- `agent-platform/services/agent/src/atlas_agent/schemas/agent.py:217`
- `agent-platform/services/agent/src/atlas_agent/sandbox/session_pod/__init__.py:388`
- `agent-platform/libs/engine/src/atlas_engine/contracts/spec.py:232`

## 现状

`cli_type` 是自由字符串，适配器命令按类型配置，契约注释也写了 `"claude-code" / "codex"`。但是：

- `_model` 里 `cli_type != "claude-code"` 直接返回 `None`，不取 Key，也不报错。
- 会话 Pod 固定注入 `ANTHROPIC_*`、`CLAUDE_CODE_*` 变量。

## 影响

配置第二种 CLI 后，智能体能建、能保存，运行时却没有平台模型和 Key，只能从 CLI 自己的报错里倒查。接入时要改多个文件里的分支。

## 建议

定义 `CliAdapter`（要不要平台模型、模型如何转成环境变量、配置目录变量名），按 `cli_type` 注册，先只实现 Claude Code。没注册的类型在**保存时**就拒绝。

**成本**：中。回归 CLI 智能体的建、存、跑，以及本机 CLI。
