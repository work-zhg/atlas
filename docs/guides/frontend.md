# 前端规范

各产品的页面都是 Next.js + Ant Design + react-query，在同一个 pnpm workspace 里（[pnpm-workspace.yaml](../../pnpm-workspace.yaml)）。手机 App（[agent-platform/mobile/](../../agent-platform/mobile/README.md)）单独安装。标了「查」的由 `make conventions` 检查，进 CI。

## 共享包

写页面之前先看有没有现成的。

| 包 | 有什么 |
|---|---|
| [@atlas/ui](../../packages/ui/) | 主题、页头、工具栏、表格、卡片网格、分页、报错文字。**所有页面都用** |
| [@atlas/site](../../packages/site/README.md) | 站点的 Next 配置、地址里的编号。**所有站点都用** |
| [@atlas/web-core](../../packages/web-core/README.md) | 发请求、`ApiError`、登录续期、CSRF 头、数据级别比较、存成文件。**所有请求都经它** |
| [@atlas/api-types](../../packages/api-types/README.md) | 各服务接口的类型，由后端生成，不手改 |
| [@atlas/shell-ui](../../packages/shell-ui/README.md) | 顶栏：切换应用、头像、个人中心地址 |
| [@atlas/chat-ui](../../packages/chat-ui/README.md) | 对话界面 |
| [@atlas/ops-ui](../../packages/ops-ui/README.md) | 运营应用的外壳、登录和模块权限、系统参数 / 系统任务 / 份额三个通用页 |
| [@atlas/appconfig-ui](../../packages/appconfig-ui/README.md)、[@atlas/jobs-ui](../../packages/jobs-ui/README.md) | 系统参数面板、定时任务面板 |
| [@atlas/model-params-ui](../../packages/model-params-ui/README.md)、[@atlas/mcp-forms-ui](../../packages/mcp-forms-ui/README.md) | 模型参数、MCP 服务的表单 |

共享组件从参数接收数据，不写死某个应用的接口。共享包以源码形式被引用，用到哪个就写进 `next.config.mjs` 的 `packages`。

## 列表页

```tsx
const paging = usePaging(filterKey);          // 筛选一变就回到第一页
const q = useThings(paging.page, filter);     // 筛选、翻页都在服务端
<PageHead title="…" sub="这一页是做什么的" />
<ListToolbar extra={<Button type="primary">新建</Button>}>…搜索、筛选…</ListToolbar>
<DataTable rowKey="…" dataSource={q.data?.items} loading={q.isLoading} error={q.error}
  onRetry={() => void q.refetch()} pagination={paging.pagination(q.data?.total)} empty="还没有…，点「新建」加一个" />
```

- 表格只用 `DataTable`，不直接用 antd 的 `Table`；搜索只用 `SearchInput`；应用里不放自己的主题。〔查〕
- 放在卡片、抽屉、弹窗里的表格加 `inset`。
- 会增长的列表用服务端分页。`LOCAL_PAGING` 只给本来就要一次取全的，写明为什么。
- 工具栏左边先搜索、再筛选，右边放按钮；按状态筛选用 `CountFilter`。
- 操作列用 `RowActions`：最多两个文字按钮，其余收进「…」，危险操作只放在「…」里。
- 列宽：没写 `width` 的列最窄约四个字，写了的不会被压窄，放不下时表格自己左右滚动。名字、说明不设成不折行，否则一个长名字就把后面的列挤出屏幕。
- 空状态说清楚为什么是空的、下一步做什么。
- **取数失败显示原因和重试，不能显示成「没有数据」「没有权限」**：服务一忙，用户会以为东西丢了。`DataTable` 传 `error`、`onRetry`；其他地方用 `ErrorBox`。判断用 `q.isLoadingError`（一次都没取到过），不要写成 `(q.data ?? []).length === 0` 就算空。

## 报错和确认

- 显示错误只用 `errorText(e)`，不直接显示 `error.message`。〔查〕服务端出错时它只说「系统忙不过来了」，并带上能复制的编号。它只收异常，传别的对象（如校验结果）编译不过。
- 页面自己抛错用 `@atlas/web-core` 的 `ApiError(status, code, message)`，抛普通 `Error` 会被当成服务出错。
- 要按错误分情况处理，看 `code`，不匹配 `message` 的文字。
- 用户能做点什么的才说具体：额度用完了提示换模型，没权限提示找谁申请。
- 确认操作用 `modal.confirm`。`Popconfirm` 只用于编辑器里删掉还没保存的内容，上面写 `{/* 未保存：… */}`。〔查〕

## 请求

- 应用的 `src/lib/api.ts`（Agent 平台是 `src/lib/http.ts`）只说自己的接口在哪：`typedHttp<paths, "/v1">(webClient("/report/v1"))`。登录过期、续期重发、CSRF 头、错误格式都在 `@atlas/web-core`，不自己再写，也不在页面里直接 `fetch`。
- **接口的形状不手写**：`paths` 和各种 `…Out` 从 `@atlas/api-types/<服务>` 来，后端改了跑 `make api-types`，对不上的地方编译时就报错。页面上想用别的名字，在 `src/lib/types.ts` 里 `export type { BoardOut as Board }`。
- 请求的路径直接写在调用处（`api.get(`/boards/${id}`)`），不先拼进变量：编译器按路径认是哪个接口。
- 接口里说不清的内容（后端原样存的 JSON）在 `types.ts` 收窄一次，写明是谁写进去的，页面里不到处断言。
- 上限、选项、状态名称由后端给，不在前端再写一份。
- 不在循环里逐个请求；要一批数据就让后端给批量接口。

## 页面是静态文件

线上没有 Node：每个站点构建成一批文件，全部站点由同一个 Nginx 发出去（[docker/pages/](../../docker/pages/)）。所以：

- **页面里不写服务端的东西**：接口（`route.ts`）、中间件、`cookies()`、服务端取数。写了构建就不过。
- **地址里的编号用 `usePathParams`，不用 Next 的 `useParams`**：页面是构建时生成的，那时没有真的编号，`useParams` 拿到的是占位的「_」。〔查〕
- **每个 `[编号]` 目录放一个 `layout.tsx`**，漏了构建不过：

```tsx
import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/dashboards/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
```

```tsx
const { id } = usePathParams("/dashboards/[id]"); // page.tsx、共享组件里都可以用
```

- 用了 `useSearchParams` 的页面，外面包一层 `<Suspense>`，否则构建不过。
- Nginx 的路由从构建结果里推出来，加页面不用改它的配置。
- 本机 `next dev` 走的是真的动态路由，看不出上面这些问题。改了路由，按线上的样子看一遍：`uv run --script scripts/images.py build pages`，再 `docker run --rm -p 8080:8080 <打印出来的镜像>`。

## 地址

线上页面在子路径下（如 `/report-ui`），本机开发默认没有，所以下面几种写法本机正常、线上会丢前缀：原生 `<a href>`、`window.open`、`window.history.replaceState`。能用 Next 的 `Link`、`router` 就用；改了这类代码，带上前缀验一次：

```bash
NEXT_PUBLIC_BASE_PATH=/report-ui pnpm --filter atlas-report-web dev
```

`NEXT_PUBLIC_*` 在构建时写死，改了要重新构建。

## 页面怎么组织

- **先问用户来这里要做什么**，按用户的习惯组织，不按系统内部的模型组织。
- **一个功能只放一个地方**，同一件事不分散在两个菜单里。
- 一眼看不出为什么存在的页面不要做，包括只为展示内部结构的只读页。
- 没有明确需求的选项不做成配置，用合理的默认值。
- 不写解释设计的长文字；一句话说不清的，多半是页面要改。

## 新建一个前端

| 文件 | 写什么 |
|---|---|
| [pnpm-workspace.yaml](../../pnpm-workspace.yaml) | `packages` 加 `<产品>/web` |
| `<产品>/web/` | 照[报表平台的页面](../../report/web/)：`next.config.mjs`（`siteConfig`）、`src/lib/api.ts`、`src/lib/providers.tsx`；`layout.tsx` 里引入 `@atlas/ui/src/theme/tokens.css` |
| [deploy/images.yaml](../../deploy/images.yaml) | `sites` 加 `<产品>-web`：路径、页面前缀和接口地址。构建和部署都看这一处 |
| [routes.yaml](../../infra-platform/gateway/routes.yaml) | `{name: <产品>-ui, kind: ui}` |

## 运营应用

给平台运营人员用的页面，**一个系统一个应用，归这个系统的团队**，和给企业用的页面分开。运营中心（[opscenter/web/](../../opscenter/web/)）只放跨系统的事：租户、自助注册、初始化总览、接入的系统、运营审计。

判断放哪：只调一个系统的运营接口，就放这个系统的应用；要编排几个系统，才放运营中心。

- 位置：`<产品>/ops-web/`；Agent 平台的几个服务在 `agent-platform/ops-web/<系统编码>/`。
- 编码用 [systems.py](../../opscenter/services/opscenter/src/atlas_opscenter/systems.py) 里登记的，站点名 `<编码>-ops-web`、页面 `/<编码>-ops-ui`，运营中心按这个规则跳过去。
- 接口都经运营服务：应用的 `src/lib/api.ts` 里用 `opsOf<接口说明>("<编码>")` 起个名字（照[技能的](../../agent-platform/ops-web/skill/src/lib/api.ts)），路径和返回类型来自 `@atlas/api-types`。权限、签名、审计在那里做，页面不直连自己的后端；要新接口，先在运营服务的 `proxy_rule` 白名单里放行。
- 跳到别的运营应用用原生 `<a href={opsUrl("<编码>", "/路径")}>`：它们是不同的站点，Next 的 `Link` 会加上自己的前缀。

新建一个：照[知识库的](../../agent-platform/ops-web/knowledge/)抄一份，改 `src/ops.ts`（编码、名称、菜单）和 `package.json` 里的开发端口，再按上表登记 workspace、镜像、网关。漏了哪处，`scripts/tests/test_ops_ui.py` 会指出来。

## 提交前

```bash
pnpm -r typecheck
pnpm -r --if-present test
make conventions
```

界面改动在浏览器里实际点一遍：正常、空、出错、没权限四种情况都看。
