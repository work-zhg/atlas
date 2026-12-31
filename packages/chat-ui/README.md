# @atlas/chat-ui

Atlas 的对话组件 —— **Atlas 前端（`web/`）与 AI TeamFlow 前端（`teamflow/web/`）共用同一份实现**。
对话的任何升级（新事件类型、卡片、交互）改这里，两边重新构建即生效，不维护第二套。

## 内容

| 目录 | 说明 |
| --- | --- |
| `chat/ThreadConversation.tsx` | 一条会话的完整对话区：头部、消息流（实时轨迹 / 审批 / 子智能体 / 待办 / 压缩）、输入框 |
| `chat/*` | 消息流与各类卡片、会话事件流 hook、样式 |
| `references/` | 对话里引用别的系统的内容、显示它改了什么：目录抽屉、输入框和消息上的引用、回复下面的改动和撤销。一个系统实现一份 `ReferenceSource`（`source.ts`），现在有 Wiki（`wiki.ts`），智能体启用了对应的技能才显示 |
| `lib/` | 事件契约、事件归约、会话 SSE（发请求、错误、登录在 `@atlas/web-core`） |
| `api/` | 会话 / 运行的读写 hooks；形状来自 `@atlas/api-types/agent`，`types.ts` 只起页面上用的名字 |
| `theme/` | 设计变量 `tokens.css` 与 antd 主题 —— 设计系统唯一来源 |
| `client.tsx` | 注入点 `AtlasClientProvider`：接口在哪、带什么头（`@atlas/web-core` 的 `ClientConfig`；组件不读环境变量） |

## 用法

```tsx
import { AtlasChatTheme, AtlasClientProvider, ThreadConversation } from "@atlas/chat-ui";
import { webClient } from "@atlas/web-core";
import "@atlas/chat-ui/src/theme/tokens.css";

<AtlasClientProvider config={webClient(apiBase)}>
  <AtlasChatTheme style={{ height: 640 }}>   {/* 嵌入方用；Atlas 全站已是该主题 */}
    <ThreadConversation threadId={id} readOnly={!canSend} />
  </AtlasChatTheme>
</AtlasClientProvider>
```

- Atlas：`apiBase` = Atlas 后端（`web/src/lib/http.ts` 的 `atlasClient`）。
- TeamFlow：`apiBase` = 节点的 Atlas 会话代理 `/api/v1/processes/{流程}/nodes/{节点}/atlas`，
  权限（读：团队成员；写：执行人）在 TeamFlow 后端守住（`teamflow/src/atlas_teamflow/api/atlas_proxy.py`）。

## 约定

- `references/` 直接调那个系统的接口（Wiki 是 `/wiki/v1`），用使用者本人的登录，不经过 Atlas 后端，也不经过 `AtlasClientProvider`。
- 定时任务的草稿卡片由宿主给：`ThreadConversation` 的 `renderTaskDraft` 拿到草稿、画出能点「创建」的卡片。不给的宿主（TeamFlow、手机 App）把这一步显示成普通的工具调用。
- 没有页头的宿主（`hideHeader`）只显示改动，不显示目录、不收引用；要自己放入口的，`headerExtra` 写成函数，拿到入口再摆。
- 以源码形式被消费：消费方 `next.config` 的 `transpilePackages` 含 `@atlas/chat-ui`。
- 依赖在前端 workspace（仓库根 `pnpm-workspace.yaml`）里安装，React / antd / react-query 与消费方是同一实例（peerDependencies）。
- 组件里调用的接口路径与 Atlas 后端完全一致；新增调用的接口时，TeamFlow 代理的放行清单（`atlas_proxy.py`）要同步。
- 改完跑：`pnpm --filter atlas-web check`、`pnpm --filter atlas-teamflow-web typecheck`、`cd packages/chat-ui && pnpm typecheck`。

## 版本

- 1.0.0：跟随 Atlas 的对外契约变更（改造计划 A2）—— run 状态 `awaiting_approval` 换成 `awaiting_user`，
  智能体类型 `acp` 改名 `cli`。按旧取值写的消费方要一起改。
