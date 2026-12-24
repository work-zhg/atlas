# 13 · 模型网关的扣费和释放并发格任务没有保存引用（已修）

> **已修**：atlas_lifecycle 新增 Background：存着任务的引用、失败记日志、停机时先等它们做完再关 Redis 和数据库；记花费、释放并发格、重新加载配置都改用它。

**级别**：P2

## 位置

- `agent-platform/services/modelgateway/src/atlas_modelgateway/gateway/invocation.py:636`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/gateway/invocation.py:639`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/gateway/config.py:435`

## 现状

调用结束后用 `create_task(...)` 异步累加花费、释放并发格，返回的任务没有保存。`config.py:435` 重新加载配置的任务也是这样。asyncio 只持有任务的弱引用。仓库里其他地方已有 `_BACKGROUND` 集合的写法。

## 影响

- 任务可能在执行完之前被回收；进程退出时也没有等待它们，最后几笔花费可能不计入额度。
- 释放失败时，市场模型的并发格要等 15 分钟租约过期才放出，期间并发上限偏小。

没有实际复现任务丢失，这是按 asyncio 的已知行为判断的。

## 建议

放进一个任务集合，完成后移除并记录异常；停机时等待集合清空（有上限时间），再关闭 Redis 和数据库。

**成本**：小。回归额度、并发限制和优雅停机。
