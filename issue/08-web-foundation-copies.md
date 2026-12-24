# 08 · 各前端应用各有一份请求与登录刷新、图标、级别和配色（已修）

> **已修**：新包 @atlas/web-core 统一发请求、读错误、登录续期、数据级别，7 个前端和手机 App 都用它；图标、头像合进 @atlas/ui。后端只剩一种错误格式 {code, message, details, request_id}，旧字段全删；模型网关数据面按模型协议写，连接器的错误由设备网关翻译。

**级别**：P2

## 位置

- `coderepo/web/src/lib/api.ts:44`
- `kms/web/src/lib/api.ts:44`
- `report/web/src/lib/api.ts:44`
- `opscenter/web/src/lib/api.ts:51`
- `usercenter/web/src/lib/api.ts:54`
- `packages/chat-ui/src/lib/session.ts:41`
- `kms/web/src/components/Icon.tsx:2`
- `coderepo/web/src/components/Icon.tsx:2`
- `report/web/src/components/Icon.tsx:2`

## 现状

- **登录刷新和请求封装**：CSRF、401 单飞刷新、跳登录页，有 6 份。`coderepo` 与 `report` 的 `api.ts` 约八成重复。TeamFlow 的 `api.ts` 没有自己实现刷新。
- **422 校验错误**：只有运营中心会解析出具体字段（`validationText`），其余几份没有。
- **图标**：注释写明逐个「拷自」上一个应用，共 6 份实现。
- **级别 `RANK`** 有 4 份，**头像配色** 有 6 份。

## 影响

登录机制改一次要改 6 处，漏掉的应用会反复跳登录页。新建应用只能继续复制。运营中心对 422 的改进，其他应用没有享受到。

## 建议

1. `@atlas/ui` 或新的 `@atlas/web-core` 提供 `createApi({ base, prefix, parseError })`，刷新、CSRF、跳转统一到一份。
2. 图标合并到 `@atlas/ui`。
3. `RANK`、头像配色一并收进去；级别的**显示名称**各产品含义不同，保留在各应用。

**成本**：中。逐个应用替换，回归登录过期、登出、写请求和报错提示。
