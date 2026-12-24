/**
 * 请求的唯一出口。同源：部署时经 API 网关的 /uc/api/…（页面在 /uc-ui，前后端名字不同）；
 * 本地开发走页面自己的 /api（next.config 转给用户中心后端）。
 * CSRF、令牌过期重放、错误转成 ApiError 都在 @atlas/web-core；返回值的类型由路径得到。
 */
import type { paths } from "@atlas/api-types/usercenter";
import { typedHttp, webClient } from "@atlas/web-core";

/** 部署子路径（与 next.config 的 basePath 一致）。<a href>、整页跳转不会自动加，要手动拼。 */
export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

const client = webClient(`${process.env.NEXT_PUBLIC_API_BASE ?? BASE_PATH}/api/v1`);

export const api = typedHttp<paths, "/api/v1">(client);

/** 登录、登出回 401 说的是「凭据不对」，不是令牌过期：不刷新、不重放 */
export const authApi = typedHttp<paths, "/api/v1">({ ...client, refresh: undefined });
