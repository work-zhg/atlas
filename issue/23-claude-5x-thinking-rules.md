# 23 · Claude 5.5、5.6 沿用了 Claude 5 的参数登记，请求可能被拒绝

**级别**：P2

## 位置

- `agent-platform/services/modelgateway/src/atlas_modelgateway/migrations/versions/m0007_param_registry.py:58`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/migrations/versions/m0007_param_registry.py:94`
- `agent-platform/services/modelgateway/src/atlas_modelgateway/gateway/format/codecs.py:287`
- `agent-platform/web/src/features/models/ModelForms.tsx:291`

## 现状

迁移 `m0007` 按名字给当时已经登记的模型写参数：`claude-opus-5*`、`claude-sonnet-5*`、`claude-fable-5*` 各一份。5.5、5.6 的名字也对得上，于是得到了和 5 一样的登记，但它们的规矩变了：

| 登记的 | 5.5、5.6 实际 | 依据 |
|---|---|---|
| 带回历史里的思考块 | 会核对思考块前面的内容变没变。变了的话，Opus 5.6、Sonnet 5.6、Fable 5.2 返回 400；Opus 5.5、Sonnet 5.5、Fable 5.1 可能返回 400 | [核对历史](https://platform.claude.com/docs/en/build-with-claude/preserved-thinking/prefix-checks) |
| Opus、Sonnet 可以关闭思考，写成 `disabled` | Opus 5.5、Opus 5.6、Sonnet 5.6 不能关；Sonnet 5.5 要写 `between_tools` | [关闭思考](https://platform.claude.com/docs/en/build-with-claude/thinking/turn-off) |

平台会改历史的地方不少：[21](21-history-changes-between-turns.md) 说的两种、清掉旧的工具结果、旧图片换成说明、压缩、临时附上的提醒。网关没有用厂商给的「对不上就忽略」开关。

迁移以后新登记的模型不受影响：历史思考块默认去掉，除非登记的人选了「带回」。

## 影响

如果线上用了这几个模型：会话聊到一半会开始报错，而且换一句话再发还是错，因为变了的历史一直在；选了关闭思考的，每次请求都会失败。

这一条是读代码、对照官方文档得出的，没有用真实接口试过，也没有查线上登记了哪些 Claude 模型。

## 建议

1. **先查线上**：模型平台里有没有 5.5、5.6，登记的是什么。有的话，在登记页上把历史思考块改成「去掉」，关闭思考那一项删掉，不用发版。代价是模型看不到自己之前的思考。
2. 登记里加一项「对不上就忽略」。打开时，网关带上 `thinking.block_binding.prefix_mismatch_behavior: "drop_block"` 和它要的测试版请求头 `thinking-binding-controls-2026-08-01`；关闭思考的请求不能带，带了也是 400。
3. 厂商会在回答里列出忽略了哪几块，网关记进日志。官方不建议拿这个开关掩盖历史一直在变，所以 21 仍然要修。
4. 加一种「关闭」的写法 `between_tools`，给 Sonnet 5.5 用。

**成本**：第 1 条小；其余中。回归换线路时去掉思考块、关闭思考时降低力度。
