# D04 · 登录失败封禁的规则已经改了，多数图还是旧规则（已修）

> **已修**：组件图、路由图、认证图、时序图和整体设计都改成现在的规则：同一 IP 上同一账号 10 次、同一 IP 100 次，各封 30 分钟，只拦登录；几台网关用 Redis 合计。顺带改正：刷新令牌存在用户中心的库里，不在 Redis

**严重程度**：高　**类型**：文档过期

## 位置

- `c4-model/apigateway/component-gateway.html:134`
- `c4-model/apigateway/code-auth.html:274`
- `infra-platform/gateway/src/atlas_gateway/lua/atlas_gw/ban.lua:22`
- `infra-platform/gateway/routes.yaml:47`

## 不一致的地方

| | 图上（组件图、时序图、整体设计） | 代码 |
|---|---|---|
| 计数 | 按 IP，10 分钟 20 次 | 「IP + 账号」10 次；IP 100 次 |
| 封什么 | 这个 IP 的所有请求、所有站点 | 只封登录接口 |
| 多台网关 | 组件图写在共享内存 | 可配 Redis 合并计数 |

`code-auth.html` 自己也前后矛盾：描述已改成两级计数，配置元素仍写 `threshold = 20`。

## 影响

这是安全规则。处理「整个办公室被封」之类的问题时，会按错误的规则判断。原规则正是因为误伤同一出口 IP 的人才改掉的。

## 建议

以代码为准，更新组件图、`code-routing.html`、`dynamic-web-jwt.html`、`design-api-gateway.html`，并改掉 `code-auth.html` 里的旧阈值。
