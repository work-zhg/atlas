# @atlas/api-types

各后端服务接口的类型，一个服务一个文件（`src/<服务>.d.ts`）。只有类型，没有运行时代码。

★ 由 [scripts/api_types.py](../../scripts/api_types.py) 从后端代码生成，不要手改。

## 改了接口以后

```bash
make api-types          # 全部重新生成（十几秒，不用起服务、不连库）；只生成一个：uv run python scripts/api_types.py write report
make api-types-check    # 只查不改，CI 跑的就是它
```

生成的文件和后端代码一起提交。前端用到的字段没了、改了名，`pnpm -r typecheck` 会指出是哪一行。

## 怎么用

```ts
import type { BoardOut, paths } from "@atlas/api-types/report";
import { typedHttp, webClient } from "@atlas/web-core";

const api = typedHttp<paths, "/v1">(webClient("/report/v1"));
const board: BoardOut = await api.get(`/boards/${id}`);
```

| 名字 | 是什么 |
| --- | --- |
| `paths` | 全部接口：路径 → 方法 → 参数、请求体、返回。给 `typedHttp` 用 |
| `BoardOut`、`BoardIn` …… | 每个结构，名字和后端的类名一样 |
| `XxxInput` | 同一个结构，请求和返回的样子不一样时（请求里有默认值的可以不给，返回里一定有），请求用的那个 |

- 只能 `import type`、`export type`：构建站点时没有这个包（它不进成品，改了接口不用重新构建每个站点），写成普通的 `import` 会构建失败。
- 错误响应不在这里：所有接口出错都是同一种格式，由 `@atlas/web-core` 的 `ApiError` 接。
- 后端说不清的内容（原样存的 JSON）生成出来是 `{ [key: string]: unknown }`。先看能不能在后端写明，不能的再由前端在 `types.ts` 收窄。
