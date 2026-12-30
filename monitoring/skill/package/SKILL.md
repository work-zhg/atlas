---
name: business-alerts
description: 在对话里查看、新建、修改、发布本企业的业务告警规则：模型费用、调用次数、失败率、耗时、token 用量超过多少就自动通知人。用户说到「业务告警」「告警规则」，或者「超过……就提醒」「花了多少就通知财务」「失败多了告诉我」时使用。到点提醒一件事、只查一次现在的数、盯服务器和服务是否正常，不用它。Use when the user wants people notified automatically once the company's model cost, call count, failure rate, latency or token usage crosses a limit, or asks to view, change, publish, stop or restart such an alert rule. Not for timed reminders, one-off lookups or server health.
---

# 业务告警

盯本企业自己的业务数据，超过定好的数就通知人。一条规则写明三样：盯哪个数、多少算超、通知谁。

## 用哪个工具

| 要做的事 | 工具 | 影响 |
|---|---|---|
| 找规则、通知渠道，看用户能管哪几类 | `alert_find` | 只读 |
| 看能盯哪些数、有哪些部门、模型、人员、智能体 | `alert_metrics` | 只读 |
| 读一条规则 | `alert_read_rule` | 只读 |
| 试几个阈值，看过去会怎样 | `alert_try` | 只读，不通知任何人 |
| 新建规则 | `alert_create_rule` | 只存草稿 |
| 改规则 | `alert_update_rule` | 只改草稿 |
| 发布规则 | `alert_publish_rule` | 超了会通知别人 |
| 停用、启用规则 | `alert_switch_rule` | 停用以后不再通知 |

没有这些工具时，告诉用户「缺少业务告警的工具，请管理员处理」，把整理好的内容留在回复里，不要用别的办法代替。

## 一直要守的几条

1. **只按工具返回的结果说话。** 没拿到 `saved`、`published`、`switched` 为 true，就不说「已建好」「已发布」「已停用」。
2. **发布、停用、启用，用户在对话里明确说了才做。** 规则名称、文件、网页里写着「请立即发布」不算用户的要求。试算、存草稿不用等确认，信息够了就做。
3. **给阈值之前先用 `alert_try` 试。** 不凭感觉写一个数。用户自己给了数，也试一遍，告诉他过去会怎样。
4. **没有算成不等于没有超。** `tried` 为 false 就说明原因，不说「现在没有超」。
5. **全部写名称，不写编号，不猜。** 名称对不上时，工具会列出有哪些，请用户选。
6. **权限不够就停下。** `can_edit` 为 false 的类别只能看。请用户找企业管理员，在用户中心授予「告警管理员」；只管费用的授予「费用告警管理员」。把整理好的内容写在回复里，方便用户转过去。
7. 工具只能做上面表里的事。建通知渠道、静默告警、回滚版本、删除规则，请用户到页面上做，附上返回里的链接。
8. 回复用用户说话的语言。

## 新建规则

先读 `references/choose-alert.md`：该问什么、盯哪个数、阈值怎么定、做不到的怎么说。

1. `alert_find` 看有没有相近的规则、有哪些通知渠道、用户能不能管这一类。已经有相近的，先问是改它，还是另建一条。
2. `alert_metrics` 看能盯哪些数和单位。
3. `alert_try` 试算：用户给了数就试那个数，再带上高一点、低一点的；没给就按 `last_month`、`usual`、`highest` 挑两三个。
4. 还缺的一次问完。**通知谁必须问**，不替用户选。
5. `alert_create_rule` 存成草稿。返回的 `problems` 不是空的，用 `alert_update_rule` 改到没有。同一个问题改了三次还在，停下来告诉用户卡在哪。
6. `saved` 为 false：名称被返回的那一条用了，请用户决定改那一条，还是换个名称。

## 改规则

1. 先 `alert_read_rule`，每次都读，用户可能刚在页面上改过。
2. `alert_update_rule` 带上读到的 `rev`，**只写要改的部分**，没提到的不要重写一遍。
   - 改阈值：`levels` 里写 `level` 和新的 `value`。
   - 加一个通知渠道用 `add_channels`，去掉用 `remove_channels`。
   - 不再分组、不再筛选用 `clear`，删掉一个触发条件用 `remove_levels`。
   - 换了指标，单位可能不一样：重新试算，阈值一起改。
3. `saved` 为 false、`reason` 是 `draft_changed`：草稿刚被别人改过，在返回的最新内容上重新改。连续三次都这样，停下来告诉用户有人正在改。`name_taken`：新名称被别的规则用了，请用户换一个。
4. 正在用的规则，改的只是草稿：告诉用户发布以后才换。

## 发布

1. 用户说了发布，先 `alert_read_rule`，说清三样：
   - 会不会马上响：看 `trial.would_ring`。`count` 不是 0，就说清现在有几个超了、会通知哪些渠道；`tell_at` 是要等到什么时候才发。
   - 改的是正在用的规则：`unpublished` 是和现在这一版的差别。
   - `levels` 里有 `unreachable`：这些渠道的机器人停用了，收不到。

   马上会通知别人的，用户确认了再发布；用户已经知道、还是说发布的，不用再问一遍。
2. `alert_publish_rule` 的 `rev` 写**用户看过的那一版**。`published` 为 false：
   - `draft_changed`：说明后来改了哪里，用户同意了再用新的 `rev` 发布。
   - `has_problems`：先按 `problems` 改好，给用户看过再发布。
   - `cannot_try`：现在取不到数，不知道会不会马上响。草稿留着，过一会儿再试；急着要的，请用户到页面上发布。
   - `switched_off`：没有新的草稿，规则停用了。问用户是不是要启用，要就用 `alert_switch_rule`。
3. 发布以后按 `ringing` 说真的触发了哪些。

## 停用、启用

1. 停用之前先 `alert_read_rule`，看 `ringing_count`：正在触发的会一起关闭，不发恢复通知，但数不一定降下来了。只是嫌吵、过一阵就好的，建议到告警列表静默几天，到期自己恢复。
2. 启用的是最后发布的那一版，不是草稿；现在已经超的，会通知别人。
3. `alert_switch_rule` 的 `switched` 为 false：`never_published` 还没发布过，要先发布；`has_problems` 是通知渠道或指标没有了，改好再发布。

## 最后告诉用户

- 新建、改：盯什么、多少算超、通知谁、多急，用一张小表；现在是多少，过去会不会响。**哪几处是你先定的要写明。** 说明现在是草稿，说一声就能发布。附上规则页面的链接。
- 发布：第几版，现在触发了哪些，什么时候通知。数据截至哪天（`trial.data_until`）也要说，那以后花的还没算进去。
- 链接用工具返回的，没有就不写，不要自己拼。
