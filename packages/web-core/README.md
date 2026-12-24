# @atlas/web-core

所有前端和手机 App 共用的底层：发请求、读错误、登录续期、数据级别。纯 TypeScript，不依赖 React、antd 和浏览器以外的东西。

## 内容

| 文件 | 说明 |
| --- | --- |
| `http.ts` | `makeHttp(client)` 得到 `get / post / put / patch / del / putFile / text / file`；`send` 拿原始响应（流式、下载）；`retryServerError` 给 react-query 用 |
| `typed.ts` | `typedHttp<paths, 前缀>(client)`：同样的方法，返回值、请求体、查询参数的类型按路径从后端的接口说明推出来 |
| `errors.ts` | `ApiError`：`status`、`code`（按它判断怎么做）、`message`（直接给人看）、`details`、`requestId` |
| `session.ts` | `webClient(apiBase)`：带登录 Cookie、CSRF 头，401 时续期一次再重发；`loginUrl`、`logout` |
| `level.ts` | 数据级别 `Level` 的比较：`atLeast`、`higher` |
| `save.ts` | `saveFile`：让浏览器把内容存成文件 |

## 用法

每个应用只说自己的接口在哪：

```ts
import type { paths } from "@atlas/api-types/report";
import { typedHttp, webClient } from "@atlas/web-core";

export const api = typedHttp<paths>(webClient(process.env.NEXT_PUBLIC_REPORT_API_BASE ?? "/report"));

const boards = await api.get("/v1/boards", { q }); // 路径写错、参数写错，编译时就报错
```

路径直接写在调用处，不先拼进变量：编译器按它认是哪个接口。

手机 App 没有同源 Cookie，自己给 `ClientConfig`（接口地址、请求头、怎么续期）。

## 约定

- 错误只有一种格式：`{code, message, details, request_id}`。判断用 `code`，不匹配文字。
- 不是这种格式的回答（代理、网关自己回的）：5xx 说「系统忙不过来了」，`code` 是 `HTTP_<状态码>`。
- 以源码形式被消费：消费方 `next.config` 的 `transpilePackages` 含 `@atlas/web-core`。
