/**
 * 请求的唯一出口。同源：接口经 API 网关（/teamflow/api/…）转到 TeamFlow 后端。
 * 登录、CSRF、令牌过期重放、错误转成 ApiError 都在 @atlas/web-core；返回值的类型由路径得到。
 */
import type { paths } from "@atlas/api-types/teamflow";
import { typedHttp, webClient } from "@atlas/web-core";

/** 部署子路径（与 next.config 的 basePath 一致）。<a href>、整页跳转不会自动加，要手动拼。 */
export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

/**
 * 接口的同源前缀：经 API 网关是 /teamflow（页面在 /teamflow-ui，前后端名字不同）；
 * 本地开发不设，走页面自己的 /api（next.config 转给后端）。
 */
export const API_ROOT = `${process.env.NEXT_PUBLIC_API_BASE ?? BASE_PATH}/api/v1`;

/** 要自己读响应的（事件流、文件内容）用它配合 send */
export const client = webClient(API_ROOT);
export const api = typedHttp<paths, "/api/v1">(client);

/**
 * Agent 平台的接口（经网关 /atlas）：节点对话组件直连它，读对话、事件流、回答、接管、停止都不经 TeamFlow；
 * 开新一轮另经 TeamFlow（ThreadConversation 的 submitRun）。
 */
export const atlasClient = webClient(process.env.NEXT_PUBLIC_ATLAS_API_BASE ?? "/atlas");

/** Agent 平台的页面（经网关 /atlas-ui）：「在 Atlas 里编辑智能体」之类的链接。 */
export const ATLAS_UI_BASE = process.env.NEXT_PUBLIC_ATLAS_UI_BASE ?? "/atlas-ui";
