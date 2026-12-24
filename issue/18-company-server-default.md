# 18 · 手机端默认服务器写死为公司线上地址（已修）

> **已修**：代码里不再带任何一家的地址：打正式包没给 EXPO_PUBLIC_DEFAULT_SERVER 就失败（metro.config.js）；连接器的帮助改成示例域名。

**级别**：P3

## 位置

- `agent-platform/mobile/src/lib/session.tsx:30`
- `agent-platform/device/connector/src/atlas_connect/cli.py:277`

## 现状

没有设置 `EXPO_PUBLIC_DEFAULT_SERVER` 时，默认连 `https://atlas.techstz.com`。注释说明了可以在打包时覆盖，用户也能在登录页修改。连接器的帮助文字也用了这个域名。

## 影响

给私有化客户打包时忘了设变量，App 会默认把用户引到公司线上，账号密码也会提交到那里。

## 建议

正式打包（EAS production）时变量缺失就让构建失败；开发环境可以保留默认值。帮助文字改用 `https://atlas.example.com`。

**成本**：小。只影响打包流程。
