# V09 · 监控指标的规则刚发布，「正在触发」是空的，没说明要等一会儿

**级别**：P3

## 位置

- `monitoring/services/monitoring/src/atlas_monitoring/outline/rules.py:284`
- `monitoring/skill/package/SKILL.md:71`
- `deploy/server/mcp-business-alerts.yaml:164`

## 现状

技能里写「发布以后按 `ringing` 说真的触发了哪些」。PromQL 规则由 Prometheus 判断，发布以后要先加载规则再计算，实测约 80 秒才触发，所以发布时返回的 `ringing` 一定是空的。

一次它说「正在触发」，另一次说列表是空的、请用户自己去钉钉看有没有收到。

## 影响

用户刚发布就看到「没有触发」，会以为规则没生效。

## 建议

PromQL 规则发布以后，返回里加一项，说明大约多久以后开始判断；技能里写明按它告诉用户，不说已经触发。

**成本**：小。
