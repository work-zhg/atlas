# @atlas/ops-ui

运营页面共用的底子：菜单、外壳、登录和权限。一页该放哪个站点、怎么加，见 [docs/guides/frontend.md](../../docs/guides/frontend.md) 的「运营页面」。

| 文件 | 说明 |
| --- | --- |
| `nav.ts` | **两个应用（运营中心、监控告警）的全部菜单**：每一页属于哪个系统、谁能看。加一页在这里加一行 |
| `next.mjs` | Next 配置：`export default opsNextConfig()`，在 [@atlas/site](../site/README.md) 的上面加了共用的几样；另外用到的共享包写在参数里 |
| `document.tsx` | 根布局（服务端组件），从 `@atlas/ops-ui/src/document` 引入 |
| `console.tsx` | `OpsShell`：登录、是不是运营人员、有没有这一页的权限，都过了才显示 [@atlas/shell-ui](../shell-ui/README.md) 的外壳；`OpsHome` 打开第一个能看的页面 |
| `api.ts` | `api` 调运营服务，`opsOf<接口说明>(编码)` 调某个系统的运营接口（运营服务签名后转发、记审计）；路径和返回类型来自 `@atlas/api-types` |
| `session.ts` | `useAccess()`：按模块判能看、能改、能做不可恢复的操作 |
| `pages/system.tsx` | 系统参数、系统任务：选一个系统，看它的参数和任务。只在运营中心用 |
| `quota.tsx` | 企业配额的编辑 |
| `links.ts` | `opsUrl(编码, 路径)`：别的站点上那一页的地址 |

只放几个站点都用得上的；某一个系统自己的页面、类型，放它自己的站点里。
