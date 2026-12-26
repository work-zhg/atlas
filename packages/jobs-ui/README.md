# @atlas/jobs-ui

定时任务库 `atlas_jobs`（`infra-platform/libs/jobs`）的管理界面 —— **任何挂了 `JobRoutes` 的应用直接嵌入**。
原型：`c4-model/infra-platform/ui-jobs.html`。

## 这一版的范围

只读、只有**实例任务**（原型里的「系统机制」）：定义写在代码里，每个实例各跑一份，不写执行记录。
列表（名称、执行周期、最近执行、状态）→ 详情抽屉（每个实例的运行情况、连续失败与最近错误），每 5 秒自动刷新。
原型里的新建、编辑、暂停、立即触发、执行历史、分片进度，要等库实现集群任务后再加。

★ 指标在各实例自己的内存里，定期报到状态板（atlas_jobs 的 JobBoard）；接口一次返回全部实例，面板按任务归拢。

## 内容

| 文件 | 说明 |
| --- | --- |
| `JobsPanel.tsx` | 面板：搜索、按状态筛选、列表、自动刷新；`lead` 放在搜索框左边（运营中心放「系统」下拉） |
| `JobDetailDrawer.tsx` | 详情抽屉 |
| `JobStatus.tsx` | 状态：正常、运行中、异常（连续失败） |
| `format.ts` | 周期、耗时、时刻、相对时间；每秒走一次的「现在」 |
| `api.ts` | 接口类型、请求与 hook（与 `routes.py` 一一对应） |

## 用法

```tsx
import { JobsPanel } from "@atlas/jobs-ui";

<JobsPanel endpoint={`${API_BASE}/v1/jobs`} />
```

- 宿主要有 antd 5 与 @tanstack/react-query 5（`QueryClientProvider`）；样式只用 antd 主题变量，页面标题、导航由宿主画。
- 后端：`app.include_router(JobRoutes(jobs, guard, instance=...).router)`；任务类写 `description` 才有中文名。
- 现在的宿主：

  | 页面 | 接口 | 权限 |
  | --- | --- | --- |
  | 运营中心「系统 → 系统任务」（`packages/ops-ui/src/pages/system.tsx`） | 所选系统的 `/ops/v1/jobs`，经运营服务转发 | 这个系统的模块「只读」 |
  | TeamFlow 系统设置 › 定时任务 | atlas-teamflow `/api/v1/jobs` | 流程市场「维护」级别（运营管理员） |

  运营中心一次只看一个系统，换系统时面板重新加载。

## 约定

- 错误体认三种：`{detail}`（FastAPI、知识库、两个网关）、`{code, message}`（TeamFlow）、`{error: {message}}`（Atlas）。
- 以源码形式被消费：消费方 `next.config` 的 `transpilePackages` 含 `@atlas/jobs-ui`；
  改了它，用到它的站点会自动重新构建（`scripts/images.py`）。
- 接口类型手写：改 `routes.py` 的 `JobsOut` / `InstanceJobOut` 时同步改 `api.ts`。
- 改完跑：`cd packages/jobs-ui && pnpm typecheck`、`pnpm --filter atlas-web check`。
