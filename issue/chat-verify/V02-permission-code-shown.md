# V02 · 没有 TeamFlow 权限时，把操作码直接给用户看

**级别**：P2

## 位置

- `teamflow/services/teamflow/src/atlas_teamflow/access/control.py:202`
- `teamflow/services/teamflow/src/atlas_teamflow/locales/zh-CN.json:8`

## 现状

没有权限的人在对话里建流程，工具返回「缺少操作权限：process:view」。智能体照着转告：「我的账号缺少 TeamFlow 的 `process:view` 权限」，还请用户去开「至少 `process:view`」。

监控告警同样的情况返回「没有访问权限，请联系企业管理员开通」（`monitoring/services/monitoring/src/atlas_monitoring/locales/zh-CN.json:3`）。

## 影响

用户看不懂，管理员也没法照着做：页面上分配的是角色，没有叫 `process:view` 的东西。

## 建议

提示改成缺哪个角色、找谁开通。操作码留在 `details.missing` 里，方便排查。中英文词条一起改。

**成本**：小。
