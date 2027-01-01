# 22 · 工具抛出没料到的错，整次运行失败，还报成「模型不可用」

**级别**：P1

## 位置

- `agent-platform/libs/engine/src/atlas_engine/runtime/tools.py:26`
- `agent-platform/libs/engine/src/atlas_engine/runtime/runner.py:405`
- `agent-platform/libs/engine/src/atlas_engine/contracts/errors.py:129`

## 现状

工具自己说「失败了」（`is_error`），或者参数不合规定，会变成一条失败的结果交给模型，没有问题。

工具抛出别的异常时，没有一层接住，一直冒到 `runner.py` 最外面的 `except Exception`。那里默认是模型调用出的错：日志写「模型调用失败」，`classify` 认不出来的一律归成 `ModelUnavailable`。

## 影响

- **整次运行失败**：本来只是一次调用不成功，模型可以换个办法。
- **并行的工具被掐断**：同一批里还在跑的工具没有跑完。有副作用的工具（发消息、写文件）可能做了一半。
- **查错方向是错的**：用户和日志看到的都是模型的问题，还标着「可以重试」；工具每次都抛的话，重试还是失败。
- **连续失败就停用的保护不起作用**：异常绕过了计数。

**复现**：两个工具并行，一个抛 `RuntimeError`，另一个 0.12 秒后完成。结果是 `run.failed`，`error_kind` 为 `model_unavailable`，另一个没有完成。

没有逐个查现有的工具哪些会抛这样的异常，也没有查线上的 `model_unavailable` 里有多少其实是工具出的错。

## 建议

1. 在 `to_langchain` 的 `run` 里接住 `spec.call` 抛出的异常：日志记下工具名和完整堆栈，给模型一条失败的结果「工具出错，没有完成」，不带内部细节。引擎自己的错误（`EngineError`，例如超出限额）和取消照常往外抛。
2. 只包住工具本身。权限、审批这些关卡出错仍然让整段失败：拿不准能不能做的事，不放行。
3. 补测试：并行的两个工具，一个抛异常，另一个照常完成，运行继续；同一个工具连着抛 3 次以后停用。

**成本**：小。回归工具失败、连续失败停用、子智能体超出限额、取消。
