# D22 · TeamFlow 的企业微信、钉钉、邮件汇总只有扩展点，没有实现

**严重程度**：中　**类型**：目标未实现（功能）

**状态**：待做。改由消息服务统一发，第一期先接钉钉，见[消息渠道方案第 15 节](../../agent-platform/doc/design/message-channel-design.html#s15)（2026-12-25）。

## 位置

- `c4-model/teamflow/code-inbox.html:226`
- `c4-model/teamflow/code-inbox.html:258`
- `teamflow/services/teamflow/src/atlas_teamflow/inbox/channels.py:3`
- `teamflow/services/teamflow/src/atlas_teamflow/__main__.py:41`
- `teamflow/web/src/app/(shell)/team/settings/page.tsx:4`

## 目标和现状

图上有 `WeComChannel`、`DingTalkChannel` 和每天一次的 `EmailDigest`。代码里只有接口 `NotifyChannel`，启动时没有注入任何实现，所以 `Notifier` 推送的那一步永远是空的。

前端知道这件事，把设置入口藏起来了。后端的团队渠道设置接口仍然开放，能把渠道存成「已开启」。

## 影响

评审待办只能进系统才看得到。直接调接口的人会以为开启成功，实际一条都不会发。

## 建议

- 要做：先做一个渠道（公司实际在用的），其余保留扩展点。
- 暂时不做：在图上标「未实现」；后端对没有实现的渠道拒绝开启，不要存成功。
