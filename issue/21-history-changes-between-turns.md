# 21 · 并行工具的结果顺序、移到文件里的内容，到下一轮会变样

**级别**：P1

## 位置

- `agent-platform/libs/engine/src/atlas_engine/runtime/runner.py:342`
- `agent-platform/libs/engine/src/atlas_engine/runtime/runner.py:510`
- `agent-platform/libs/engine/src/atlas_engine/kernel/context/middleware.py:78`
- `agent-platform/libs/engine/src/atlas_engine/kernel/context/offload.py:117`
- `agent-platform/libs/engine/src/atlas_engine/kernel/context/offload.py:133`

## 现状

这一轮发给模型的历史，和存进库、下一轮读回来的历史，有两处对不上：

- **顺序**：几个工具一起跑时，发给模型的结果按调用的先后排；存库按框架的 `updates` 流收，是谁先跑完谁在前。
- **移到文件里的内容**：一批结果加起来超过 `context.batch_cap_tokens`（默认 8 万 token），或者用户输入超过 8 万 token 时，问模型之前会换成「预览 + 文件位置」。换过的只在这一轮的内存里，存库的仍是全文；下一轮它已经不在末尾，不会再换。

单个工具结果超过 `context.result_limit_tokens` 的不受影响：它在记录之前就换好了，存的就是预览。

## 影响

- **多花钱**：下一轮的第一次请求，从上一轮第一处对不上的地方往后，前缀缓存都命中不了，要重新算一次。顺序这一种，只要并行的工具不是按调用的先后跑完就会发生。
- **上下文变大**：移走的内容下一轮整份回来，那一批（或那条输入）又是 8 万 token 以上，会更早触发压缩。
- **较新的 Claude 模型可能拒绝请求**：见 [23](23-claude-5x-thinking-rules.md)。

**复现**：用测试替身跑完整的引擎，模型是假的。为了容易触发，把上限调低了。

| 场景 | 这一轮发给模型 | 下一轮发给模型 |
|---|---|---|
| 两个工具并行，后一个先跑完，各返回 6000 字，批量上限调到 7000 token | 甲（全文）、乙（1140 字预览） | 乙（全文）、甲（全文） |
| 用户输入约 1.8 万字，输入上限调到 2000 token | 802 字预览 | 18628 字（全文） |

没有统计线上发生得多不多，也没有量过实际多花了多少。

## 建议

1. 一批工具结果收齐以后，按模型调用的先后存库。
2. 批量移走的结果，存换过以后的内容，和单个结果的做法一致。
3. 用户输入仍存原文（页面要显示），每次发送前按同一条规则换成预览；文件位置由消息编号决定，不再每次随机生成，这样算几次都一样。
4. 补测试：连着跑两轮，第二轮请求里的历史，开头和第一轮最后一次请求的历史逐字相同。

已经存下的历史不回头改，改了反而又变一次。[替换 LangChain 的设计](../agent-platform/doc/design/engine-loop-design.html)第 6 节会一并解决；不等替换也能先修。

**成本**：中。回归并行工具、挂起后续跑、压缩、页面上的历史消息。
