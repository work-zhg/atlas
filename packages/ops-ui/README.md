# @atlas/ops-ui

各运营应用共用的底子。谁的页面放哪、怎么新建一个，见 [docs/guides/frontend.md](../../docs/guides/frontend.md) 的「运营应用」。

| 文件 | 说明 |
| --- | --- |
| `next.mjs` | Next 配置：`export default opsNextConfig()`，在 [@atlas/site](../site/README.md) 的上面加了运营应用共用的几样；另外用到的共享包写在参数里 |
| `document.tsx` | 根布局（服务端组件），从 `@atlas/ops-ui/src/document` 引入 |
| `console.tsx` | `ServiceConsole`：登录、是不是运营人员、有没有这个系统的模块；都过了才显示外壳 |
| `frame.tsx` | 外壳：品牌处切换应用、菜单、账号；`SideList` 是左侧菜单下面的列表 |
| `api.ts` | `api` 调运营服务，`opsOf<接口说明>(编码)` 调某个系统的运营接口（运营服务签名后转发、记审计）；路径和返回类型来自 `@atlas/api-types` |
| `session.ts` | `useAccess()`：按模块判能看、能改、能做不可恢复的操作 |
| `pages/` | 系统参数、系统任务、份额与容量：每个系统一样，应用里一行引入 |
| `links.ts` | `opsUrl(编码, 路径)`：别的运营应用的地址 |

只放每个运营应用都用得上的；某一个系统自己的页面、类型，放它自己的应用里。
