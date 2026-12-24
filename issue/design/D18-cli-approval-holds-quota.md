# D18 · CLI 任务等人审批时一直占着并发份额，而且没有期限（已修）

> **已修**：CLI 等人满两分钟就挂起，让出执行槽和并发份额，有结果后接回同一轮（本机 CLI 除外）；容量、权限转发、一轮的编排、接管等图同步

**严重程度**：中　**类型**：设计不合理

## 位置

- `c4-model/agent/code-capacity.html:267`
- `c4-model/agent/code-capacity.html:508`
- `agent-platform/services/agent/src/atlas_agent/capacity.py:182`
- `agent-platform/services/agent/src/atlas_agent/cli/permission.py:16`

## 设计和现状

三条设计单独看都合理，放在一起有问题：
- 审批不设期限，等到第二天也不替用户拒绝。
- CLI 等审批时进程还在，run 的状态仍是 `running`，持有租约。
- 份额按「持有租约的 `running`」计数。

原生智能体等审批时会挂起，不占份额；CLI 会一直占着租户份额、每人上限、实例的执行槽和会话 Pod。计数时没有看 `awaiting_user`。容量图写的是「挂起、排队的 run 不占份额」，没提 CLI 是例外。

## 影响

几个人下班前留着没批的 CLI 任务，就能占满租户份额，其他人的任务一直排队。界面提示「同时运行的任务已满」，但看不出是在等谁审批。

## 建议

先决定规则，再改代码和图：
- 简单做法：计数时排除 `awaiting_user`；批准后允许短暂超出，或者重新排队。
- 只改计数还放不出实例执行槽。要彻底解决，等待超过一段时间（如 30 分钟）就停掉 CLI、记下现场，批准后恢复会话。
- 至少在「已满」提示里列出正在等审批的任务。
