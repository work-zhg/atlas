# @atlas/web-core

所有前端和手机 App 共用的底层：发请求、读错误、登录续期、数据级别。纯 TypeScript，不依赖 React、antd 和浏览器以外的东西。

## 内容

| 文件 | 说明 |
| --- | --- |
| `http.ts` | `makeHttp(client)` 得到 `get / post / put / patch / del / putFile / text / file`；`send` 拿原始响应（流式、下载）；`retryServerError` 给 react-query 用 |
| `typed.ts` | `typedHttp<paths, 前缀>(client)`：同样的方法，返回值、请求体、查询参数的类型按路径从后端的接口说明推出来 |
| `errors.ts` | `ApiError`：`status`、`code`（按它判断怎么做）、`message`（直接给人看）、`details`、`requestId` |
| `session.ts` | `webClient(apiBase)`：带登录 Cookie、CSRF 头，401 时续期一次再重发；`loginUrl`、`logout` |
| `translate.ts` | `translator(包名, 中文词条)` 得到 `t`、`t.rich`；`clauses` 把几句话用分号连成一行；`common.*` 是各处共用的词条，在本包的 `src/locales/` |
| `language.ts` | `locale()` 现在的语言，`chooseLocale` 换语言，`byName` 按当前语言给名字排序 |
| `level.ts` | 数据级别 `Level` 的比较：`atLeast`、`higher` |
| `chat-draft.ts` | 带着引用和文字打开对话页：`chatDraftUrl` 拼地址，`readChatDraft` 在对话页读出来；引用的形状 `ChatRef`、最多几项 `MAX_REFS` |
| `chat-link.ts` | 从对话打开的页面引用回原来的对话：对话页用 `withChat` 拼链接、`listenForRefs` 收；别的页面用 `takeFromChat` 认出来自哪段对话、`sendToChat` 送回去 |
| `file-tree.ts` | 一列文件路径排成目录树 `folderTree`；`baseOf`、`folderOf` |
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
