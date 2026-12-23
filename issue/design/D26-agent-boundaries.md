# D26 · Agent 服务有几处边界没有按图做

**严重程度**：低　**类型**：目标未实现（结构）

**处理（2026-12-23，分支 `refactor/align-c4`，未提交）**：
- 归档智能体：已改为发 `AgentArchived`，由会话服务归档会话。
- 服务层不再引用执行器（协议移到 `domain/`），由 import-linter 拦着。
- **Redis**（2026-12-23 决定支持拆实例）：按用途分三份，事件 `REDIS_EVENTS_URL`、跨副本通知 `REDIS_NOTICES_URL`、其余 `REDIS_URL`，不单独配就共用一个。事件那一份只有事件中继碰，有测试拦着；图已改。知识库的任务队列可用 `ATLAS_KB_CELERY_BROKER_URL` 单独放。
- 其余没有同名类的细分类没有补。

## 位置

- `c4-model/agent/agents/code-agents-config.html:206`
- `agent-platform/services/agent/src/atlas_agent/services/agent.py:555`
- `agent-platform/services/agent/src/atlas_agent/repositories/agent.py:255`
- `c4-model/agent/code-event-relay.html:43`
- `agent-platform/services/agent/src/atlas_agent/maintainer.py:111`
- `agent-platform/services/agent/src/atlas_agent/services/preview.py:78`
- `agent-platform/services/agent/src/atlas_agent/device/registry.py:127`
- `agent-platform/services/agent/src/atlas_agent/executor/collaboration.py:32`
- `agent-platform/services/agent/src/atlas_agent/services/run.py:26`

## 目标和现状

- **归档智能体**：图上发 `AgentArchived` 事件，由会话那边归档会话，「配置领域不用认识会话」。代码没有这个事件，`AgentRepository` 直接改 `thread` 表。
- **Redis**：图上写「Agent 服务里只有事件中继碰 Redis」。代码里选主、预览令牌、设备配对码、沙箱执行登记、智能体服务都直接读写 Redis。
- **会话管理和执行器互相引用**：`executor` 引用 `services` 7 处，`services` 又引用 `executor` 2 处。
- **没有拆出来的类**：83 张图的 657 个类里有 184 个没有同名实现，多数是图上画得更细的规则和值对象，如子智能体的 `SubAgentAdmission`、智能体的 `AuthSubjectPolicy`。

## 影响

目前没有发现由此产生的故障。风险在于以后改会话归档规则时，容易漏掉智能体这条路径。

## 建议

1. 归档会话改由会话服务提供方法，智能体服务来调；不一定要引入事件。
2. Redis 那句话与实际不符，改图：事件流、会话锁、取消标记归事件中继，其他用途各自管理。
3. 其余类不必补，见 `class-diagram-gap.md`。
