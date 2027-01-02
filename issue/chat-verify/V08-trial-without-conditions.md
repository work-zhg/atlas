# V08 · 试运行没写触发条件，也会提示「请输入触发条件」

**级别**：P3

## 位置

- `monitoring/services/monitoring/src/atlas_monitoring/outline/rules.py:110`
- `monitoring/services/monitoring/src/atlas_monitoring/outline/trial.py:82`

## 现状

`alert_try` 的 `conditions` 可以不写，用来先看查询结果。不写时，代码补了一个空的条件，检查时又保留了 `.when` 的问题，所以 `problems` 里总有一条「请输入触发条件」。工具说明里写着 `problems` 是「要改的地方」。

## 影响

智能体会以为自己写错了。这次它没有受影响，接着建了规则；换一个模型可能会多试一次。

## 建议

没写 `conditions` 时，不返回条件的问题，也不返回 `would_ring`。补一条单元测试。

**成本**：小。
