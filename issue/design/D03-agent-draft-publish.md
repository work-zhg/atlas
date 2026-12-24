# D03 · 智能体已有「草稿 → 发布」，图和 README 仍是「保存即新版本」（已修）

> **已修**：编辑器草稿、发布、编辑冲突、正在编辑的人都画进了 code-agents-config，README、介绍页同步改了。

**严重程度**：高　**类型**：文档过期

## 位置

- `c4-model/agent/agents/code-agents-config.html:452`
- `README.md:127`
- `agent-platform/services/agent/src/atlas_agent/services/agent.py:417`
- `agent-platform/services/agent/src/atlas_agent/services/agent.py:496`

## 不一致的地方

代码里编辑器自动保存草稿，不产生版本，「发布」才写版本；还有多人编辑冲突检查（`rev`）、正在编辑的人、试运行会话。库里多了 `draft_spec`、`draft_rev`、`draft_updated_at`、`draft_updated_by_uuid` 和 `agent_version.kind`、`note`。

C4 把「保存即新版本，版本不可变」列为设计决策，表结构里没有这些列。根 README 和 `agent-platform-intro.html` 说法相同。直接 `PATCH` 智能体仍会立即产生新版本，两条路径并存，图上也没写。

## 影响

这是智能体管理的核心流程。照图做集成会误以为改动立即生效。

## 建议

更新 `agent/agents/` 三张代码图：加上草稿、发布、编辑冲突和试运行，写清 `PATCH` 与「发布」的区别；README 和介绍页同步。
