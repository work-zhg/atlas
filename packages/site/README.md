# @atlas/site

每个站点的底子。线上没有 Node：站点构建成一批静态文件，由同一个 Nginx 发出去（[docker/pages/](../../docker/pages/)）。写页面要注意什么，见 [docs/guides/frontend.md](../../docs/guides/frontend.md) 的「页面是静态文件」。

| 文件 | 说明 |
| --- | --- |
| `next.mjs` | `siteConfig({ packages, proxy })`：站点的 Next 配置。`packages` 是用到的共享包，`proxy` 是本地开发时接口转到哪 |
| `words.mjs` | 构建、起开发服务时，把应用和 `packages` 里各包的英文词条合成 `public/locales/en-US.json`。共享包没写进 `packages`，它的英文就出不来 |
| `src/language.tsx`、`src/start.ts` | `LanguageScript`：放在根 `layout.tsx` 里，页面画出来之前定好语言、取英文词条。先看 Cookie `uc_locale`，没有就看浏览器的语言 |
| `src/use-path-params.ts` | `usePathParams("/flows/[id]")`：从地址里取编号 |
| `src/dynamic.tsx` | `dynamicSegment("/flows/[id]")`：放在 `[id]/layout.tsx` 里，生成占位页；编号一变，下面的页面重新来过 |
| `layout.mjs` | 构建完以后把文件摆好，推出 Nginx 的路由：带编号的地址 → 占位页，`redirect()` 的页面 → 跳到哪 |

## 带编号的地址怎么办到的

文件是构建时生成的，那时不知道有哪些流程。所以只生成一份占位的 `/flows/_.html`，`/flows/任何编号` 都发它；页面到了浏览器里，再从地址栏取真的编号。站内跳转时浏览器取的是同一页的数据 `/flows/编号.txt`，走同样的规则。
