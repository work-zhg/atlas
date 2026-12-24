/**
 * 请求的唯一出口：经 API 网关的 /kms/v1/…（页面在 /kms-ui，前后端名字不同）；
 * 本地开发也走 /kms，next.config 转给 KMS 服务。
 * 登录、CSRF、令牌过期重放、错误转成 ApiError 都在 @atlas/web-core。
 */
import { makeHttp, webClient } from "@atlas/web-core";

/** 管理接口的前缀：经 API 网关是 /kms（网关去掉它再转给 KMS） */
export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/kms";

export const api = makeHttp(webClient(`${API_BASE}/v1`));
