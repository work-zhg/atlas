# 前端规范

各产品的页面都是 Next.js + Ant Design + react-query，在同一个 pnpm workspace 里（[pnpm-workspace.yaml](../../pnpm-workspace.yaml)）。手机 App（[agent-platform/mobile/](../../agent-platform/mobile/README.md)）单独安装。标了「查」的由 `make conventions` 检查，进 CI。

## 共享包

写页面之前先看有没有现成的。

| 包 | 有什么 |
|---|---|
| [@atlas/ui](../../packages/ui/) | 主题、页头、工具栏、表格、卡片网格、分页、报错文字、日期和时间的显示（`date`、`dateTime`，不要自己截字符串，存的是 UTC）。**所有页面都用** |
| [@atlas/site](../../packages/site/README.md) | 站点的 Next 配置、地址里的编号。**所有站点都用** |
| [@atlas/web-core](../../packages/web-core/README.md) | 发请求、`ApiError`、登录续期、CSRF 头、数据级别比较、存成文件、多语言的 `translator`。**所有请求都经它** |
| [@atlas/api-types](../../packages/api-types/README.md) | 各服务接口的类型，由后端生成，不手改 |
| [@atlas/shell-ui](../../packages/shell-ui/README.md) | 应用外壳 `ConsoleFrame`：顶栏一级菜单、左侧二级菜单、切换应用、头像。**除 Agent 平台、用户中心、TeamFlow 以外的应用都用它**，不自己画顶栏 |
| [@atlas/chat-ui](../../packages/chat-ui/README.md) | 对话界面 |
| [@atlas/ops-ui](../../packages/ops-ui/README.md) | 运营页面的菜单登记、外壳、登录和模块权限、系统参数和系统任务两个通用页 |
| [@atlas/appconfig-ui](../../packages/appconfig-ui/README.md)、[@atlas/jobs-ui](../../packages/jobs-ui/README.md) | 系统参数面板、定时任务面板 |
| [@atlas/model-params-ui](../../packages/model-params-ui/README.md)、[@atlas/mcp-forms-ui](../../packages/mcp-forms-ui/README.md) | 模型参数、MCP 服务的表单 |

共享组件从参数接收数据，不写死某个应用的接口。共享包以源码形式被引用，用到哪个就写进 `next.config.mjs` 的 `packages`。

## 列表页

```tsx
const paging = usePaging(filterKey);          // 筛选一变就回到第一页
const q = useThings(paging.page, filter);     // 筛选、翻页都在服务端
<PageHead title="…" extra={<Button type="primary">新建</Button>} />
<ListToolbar>…搜索、筛选…</ListToolbar>
<DataTable rowKey="…" dataSource={q.data?.items} loading={q.isLoading} error={q.error}
  onRetry={() => void q.refetch()} pagination={paging.pagination(q.data?.total)} empty="暂无…" />
```

- 表格只用 `DataTable`，不直接用 antd 的 `Table`；搜索只用 `SearchInput`；应用里不放自己的主题。〔查〕
- 放在卡片、抽屉、弹窗里的表格加 `inset`。
- 会增长的列表用服务端分页。`LOCAL_PAGING` 只给本来就要一次取全的。
- 主按钮放在标题右边，一页一个；不常用的操作收进旁边的「…」，点开是抽屉。
- 标题下面不写说明，页面上不写「这一页是做什么的」「为什么这样设计」。用户看不懂的字段，把解释放进 `Form.Item` 的 `tooltip`。
- 不放统计卡、近 24 小时次数这类数字，统计和审计分析放报表平台。
- 新建、编辑用右侧抽屉 `FormDrawer`；只有一两个字段的用弹窗。看详情也用抽屉，内容多到要分页签时才单独开一页。
- 名称列放最前（`NameCell`，说明写在名称下面），时间列放在操作列前面。
- 提示条只在出了问题时出现，并带上处理入口。没权限的按钮置灰，`title` 写需要什么权限。
- 操作列用 `RowActions`：最多两个文字按钮，其余收进「…」，危险操作只放在「…」里。
- 列宽：没写 `width` 的列最窄约四个字，写了的不会被压窄，放不下时表格自己左右滚动。名字、说明不设成不折行，否则一个长名字就把后面的列挤出屏幕。
- 空状态分两种：没有数据写「暂无…」，筛选没结果写「没有符合条件的…」。
- **取数失败显示原因和重试，不能显示成「没有数据」「没有权限」**：服务一忙，用户会以为东西丢了。`DataTable` 传 `error`、`onRetry`；其他地方用 `ErrorBox`。判断用 `q.isLoadingError`（一次都没取到过），不要写成 `(q.data ?? []).length === 0` 就算空。

## 报错和确认

- 显示错误只用 `errorText(e)`，不直接显示 `error.message`。〔查〕服务端出错时它只说「系统忙不过来了」，并带上能复制的编号。它只收异常，传别的对象（如校验结果）编译不过。
- 页面自己抛错用 `@atlas/web-core` 的 `ApiError(status, code, message)`，抛普通 `Error` 会被当成服务出错。
- 要按错误分情况处理，看 `code`，不匹配 `message` 的文字。
- 用户能做点什么的才说具体：额度用完了提示换模型，没权限提示找谁申请。
- 确认操作用 `modal.confirm`。`Popconfirm` 只用于编辑器里删掉还没保存的内容，上面写 `{/* 未保存：… */}`。〔查〕

## 请求

- 应用的 `src/lib/api.ts`（Agent 平台是 `src/lib/http.ts`）只说自己的接口在哪：`typedHttp<paths, "/v1">(webClient("/report/v1"))`。登录过期、续期重发、CSRF 头、错误格式都在 `@atlas/web-core`，不自己再写，也不在页面里直接 `fetch`。
- **接口的形状不手写**：`paths` 和各种 `…Out` 从 `@atlas/api-types/<服务>` 来，后端改了跑 `make api-types`，对不上的地方编译时就报错。页面上想用别的名字，在 `src/lib/types.ts` 里 `export type { BoardOut as Board }`。只能用 `import type`、`export type`：构建站点时没有这个包，也不查类型，类型由 CI 的 `pnpm -r typecheck` 查。
- 请求的路径直接写在调用处（`api.get(`/boards/${id}`)`），不先拼进变量：编译器按路径认是哪个接口。
- 接口里说不清的内容（后端原样存的 JSON）在 `types.ts` 收窄一次，页面里不到处断言。
- 上限、选项、状态名称由后端给，不在前端再写一份。
- 不在循环里逐个请求；要一批数据就让后端给批量接口。
- 不写注释，只留工具要读的，见 [backend.md](backend.md) 的「写法」。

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

## 官网

线上的根地址 `/` 是官网 [website/index.html](../../website/index.html)：一个自带样式和脚本的 HTML 文件，不用构建，随 `pages` 镜像一起发。站内链接写同源相对路径（`/atlas-ui`、`/uc-ui/signup`），不写域名。图片、样式要内联：网关只放行 `/`，同目录的别的文件外面取不到。

- 内容是一个故事：下班前交代一句需求，五位数字员工（阿问、阿文、阿图、阿码、阿测）接力干到天亮。访客答的话、通过还是打回，会带到后面几段（PRD 条款、测试名、导出的表、最后那张班表），改一处要把后面几处一起看。**只写产品现在做得到的**：每一步都要有人点头才到下一步，所以三次点头都排在睡前，后半夜是同一步里阿码、Claude Code、阿测来回干。
- 中文和英文写在一起，**改一句话两种都要改**：页面上的字，英文写在同一个标签的 `data-en` 里（顶栏那句话是 `data-you-en`）；脚本里的字写成 `T('中文','English')`。用哪种先看 `uc_locale` Cookie，再看浏览器语言，既不是中文也不是英文的用英文，和各前端一样，但不看系统参数 `language.open`。英文比中文长，改了以后两种语言都看一遍。
- 「直接体验」的共享账号按语言分开：`guest01`～`guest04` 给中文，`guest05`、`guest06` 给英文。登录和续期都会按账号的语言改写 Cookie，所以进去之前先把账号的语言改成访客的；两种语言共用一个账号会互相改掉。
- 画面是页面自己用 WebGL 画的，滚动就是时间：每段的 `data-h` 是钟点，`data-you` 是顶栏时钟旁边那句话。镜头路线、光球（正在办的那件事）走到谁手里，都按每段的 `id` 排，增删一段要同时改 `route` 和 `RUN`。没有显卡加速时改用平面头像，系统设了「减少动态效果」时每段只画一张静止画面。改了画面，电脑、手机宽度都看一遍。
- 大标题的字体（思源宋体 Black，OFL 许可）只嵌了英文字母、数字和用到的中文。**中文标题里加了新的字（包括脚本换上去的，比如「四次」的「四」），要重新截取字体**，否则那个字会变成别的字体：从 [google/fonts](https://github.com/google/fonts/tree/main/ofl/notoserifsc) 取 `NotoSerifSC[wght].ttf`，用 fonttools 固定到 900（`fonttools varLib.instancer <ttf> wght=900`），再 `pyftsubset <ttf> --unicodes=U+20-7E,U+2019,U+201C,U+201D --text=<中文标题的字> --layout-features=kern,pwid --flavor=woff2`，转成 base64 换掉 `@font-face` 里的那段。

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

## 会变多的东西不写死

系统、应用、渠道、类型、部门这些以后会增加的东西，**加一个只该多一条数据，不该改页面**。画原型、写页面时逐项过一遍：

| 问自己 | 会变多的话 |
|---|---|
| 这组选项以后会增加吗？ | 选项从接口取，用能搜索的下拉。标签、分段按钮只给固定的几个值，如「全部 / 接收 / 发送」 |
| 名称、颜色、图标是按某几个名字写死的吗？ | 名称由后端给；不按名字分配颜色，多了分不清 |
| 按钮、菜单带着某一家的名字吗？ | 写通用的叫法，具体哪家在里面选：「创建机器人」，不写「建钉钉机器人」 |
| 新来一个要改几处？ | 只改登记的那一处。要改页面，说明设计没留好 |

- 判断「会不会增加」看业务，不看现在有几个：现在只有 3 个系统接入，不等于以后只有 3 个。
- 只留扩展的位置，不提前做：还不支持的渠道不放灰色的占位选项。
- 原型用两组数据看：现在的量，和 10 倍的量（如 3 个系统和 30 个）。变多以后换行、挤乱、找不到的，就是写死了。

反例：机器人列表上做了「Agent 平台 3、TeamFlow 1、监控告警 2」三个标签，再接一个系统就要多一个标签，十几个就排不下。应该是一个「所属系统」下拉。

## 界面文字

界面上用产品里通行的书面叫法，不把口头说的话、设计时的想法直接写上去。「写得白话」是对设计文档的要求，不用在界面上。

| 位置 | 怎么写 | 不这样写 | 这样写 |
|---|---|---|---|
| 表头、字段名 | 名词，不用问句 | 归哪个系统、谁建的、怎么办 | 所属系统、创建人、处理建议 |
| 菜单、页面标题 | 名词或「动词 + 名词」 | 一条消息怎么走 | 消息流转 |
| 按钮 | 动词开头，说清结果 | 换一份新的、去看看 | 更换凭据、查看 |
| 状态 | 固定的短词，同一个状态全站同一个叫法 | 没发出去、系统没收下 | 发送失败、投递失败 |
| 提示、报错 | 发生了什么 + 怎么处理，不拟人 | 钉钉不认这份凭据了 | 凭据失效，请更换凭据 |

- 先查同类页面和用户中心已有的叫法，同一个东西不起第二个名字，如数据权限一律叫「只读 / 读写 / Owner」。
- 界面不解释设计理由。「为什么这样做」写在原型右侧的「设计说明」里。
- 画完把表头、按钮、状态单独列出来读一遍：出现「哪、谁、什么、怎么、吗」的都要改，搜索框的提示也算。

## 多语言

界面有中文和英文，以后还会加。**页面里不直接写界面文字**，写成 key，每种语言一份词条。〔查：`make i18n`〕

```tsx
import { t } from "@/i18n";                              // 每个应用、共享包一个 src/i18n.ts

<PageHead title={t("dataset.title")} />
<p>{t("dataset.usedBy", { count: boards.length })}</p>
<p>{t.rich("dataset.noAccess", { link: (said) => <Link href="/apply">{said}</Link> })}</p>
```

词条在 `src/locales/zh-CN.json` 和 `en-US.json`。key、单复数、英文弯引号的规则和[后端](backend.md#给用户看的文字)一样；各处通用的「保存」「取消」用 `common.*`，在 `@atlas/web-core` 里。

- **一句话写成一条**，中间有链接、加粗的用 `t.rich`，不拆成几段拼：英文的语序不一样。
- 后端返回的名字、报错已经是用户的语言，直接显示。上面几条「上限、选项、状态名称由后端给」同样适用于英文。
- 后端存着几种语言的（应用、操作码），接口在 `translations` 里全给。**编辑的表单用它填**，不能用已经换过语言的 `name`，否则用英文的人一保存，中文就被盖掉了，照[用户中心的应用目录](../../usercenter/ops-web/src/lib/names.ts)写。
- 不写 `lang === "en"` 这样的分支，不按显示的文字做判断、分组、当 `key`。文字里的标点、括号也在词条里。
- 表单校验、上传失败这类 `new Error("…")` 用户也看得到，同样写成 key。
- **一个中文词在英文里有几种写法时，分成几个 key**：按钮是 Enable，状态是 Enabled；菜单和标题用复数（Datasets），列名用单数（Dataset）。
- 几句话连成一行用 `clauses`，不自己拼分号：英文句子自带句号。
- 英文平均比中文长一倍：按钮、标签、表头不写死宽度，也不靠「四个字正好放下」。
- 时间用 `date`、`dateTime`，所有语言都是 `2026-12-29 14:30:05` 这一种写法；按名字排序用 `byName`。
- 英文词条在构建时合成一个 `public/locales/en-US.json`，只有用英文的人才下载。它是生成的，不提交。
- 手机 App 同样写法，词条在 `agent-platform/mobile/src/locales/`。

## 新建一个前端

| 文件 | 写什么 |
|---|---|
| [pnpm-workspace.yaml](../../pnpm-workspace.yaml) | `packages` 加 `<产品>/web` |
| `<产品>/web/` | 照[报表平台的页面](../../report/web/)：`next.config.mjs`（`siteConfig`）、`src/lib/api.ts`、`src/lib/providers.tsx`、`src/i18n.ts` 和 `src/locales/`；`layout.tsx` 里引入 `@atlas/ui/src/theme/tokens.css` |
| [deploy/images.yaml](../../deploy/images.yaml) | `sites` 加 `<产品>-web`：路径、页面前缀和接口地址。构建和部署都看这一处 |
| [routes.yaml](../../infra-platform/gateway/routes.yaml) | `{name: <产品>-ui, kind: ui}` |

## 运营页面

给平台运营人员用的页面。看起来是两个应用：**运营中心**（企业、智能平台、数据平台、系统）和**监控告警**（告警、日志）；代码分在各产品自己的站点里，谁的接口谁的页面，用同一个外壳和同一份菜单。

判断放哪：

| 页面 | 放哪 |
|---|---|
| 只调一个系统的运营接口 | 这个系统的 `ops-web/`；Agent 平台的几个服务在 `agent-platform/ops-web/<系统编码>/` |
| 要编排几个系统（开通、关闭企业），或者每个系统都一样（系统参数、系统任务） | 运营中心 [opscenter/web/](../../opscenter/web/) |

- **菜单只在一处登记**：[nav.ts](../../packages/ops-ui/src/nav.ts)。加一页就加一行，写明属于哪个系统、谁能看。
- 系统参数、系统任务不用自己做页面：在 [systems.py](../../opscenter/services/opscenter/src/atlas_opscenter/systems.py) 里给系统写上 `SETTINGS`、`JOBS`，运营中心的这两页就能选到它。
- 编码用 `systems.py` 里登记的，站点名 `<编码>-ops-web`、页面 `/<编码>-ops-ui`。
- 接口都经运营服务：站点的 `src/lib/api.ts` 里用 `opsOf<接口说明>("<编码>")` 起个名字（照[技能的](../../agent-platform/ops-web/skill/src/lib/api.ts)），路径和返回类型来自 `@atlas/api-types`。权限、签名、审计在那里做，页面不直连自己的后端；要新接口，先在运营服务的 `proxy_rule` 白名单里放行。
- 跳到别的站点的页面用原生 `<a href={opsUrl("<编码>", "/路径")}>`：Next 的 `Link` 会加上自己站点的前缀。

系统第一次有自己的运营页面时，照[技能的](../../agent-platform/ops-web/skill/)抄一份，改编码和 `package.json` 里的开发端口，再按上表登记 workspace、镜像、网关。漏了哪处，`scripts/tests/test_ops_ui.py` 会指出来。

## 提交前

```bash
pnpm -r typecheck
pnpm -r --if-present test
make conventions i18n
```

界面改动在浏览器里实际点一遍：正常、空、出错、没权限四种情况都看，再切到英文看一遍有没有挤乱、漏翻的。
