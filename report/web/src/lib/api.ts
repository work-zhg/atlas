/**
 * 请求的唯一出口：经 API 网关的 /report/v1/…（页面在 /report-ui，前后端名字不同）；
 * 本地开发也走 /report，next.config 转给报表服务。
 * 登录、CSRF、令牌过期重放、错误转成 ApiError 都在 @atlas/web-core；返回值的类型由路径得到。
 */
import type { paths } from "@atlas/api-types/report";
import { typedHttp, webClient } from "@atlas/web-core";

/** 接口前缀：经 API 网关是 /report（网关去掉它再转给报表服务） */
const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/report";

export const api = typedHttp<paths, "/v1">(webClient(`${API_BASE}/v1`));
