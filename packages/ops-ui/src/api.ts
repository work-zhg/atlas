/**
 * 请求的唯一出口：经 API 网关的 /opscenter/api/…（各运营应用的页面在自己的 /<系统>-ops-ui，接口都是这一个）；
 * 本地开发走页面自己的 /api（next.config 转给运营服务）。
 * 登录、CSRF、令牌过期重放、错误转成 ApiError 都在 @atlas/web-core。
 *
 * sys(code) 调某个系统的运营接口：/api/systems/{code}/proxy/…（运营服务签名后转发）。
 * ★ 路径里不能有 /ops/ 段：网关对含 /ops/ 段的路径一律 404。
 */
import { makeHttp, webClient, type Http } from "@atlas/web-core";

/** 运营服务接口的同源前缀：经 API 网关是 /opscenter；本地开发不设，走页面自己的 /api。 */
const API_ROOT = `${process.env.NEXT_PUBLIC_API_BASE ?? process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/api`;

export const api = makeHttp(webClient(API_ROOT));

/** 某个系统的运营接口（经运营服务的系统代理）。endpoint 给共享面板用。 */
export function sys(code: string): Http & { endpoint: string } {
  const endpoint = `${API_ROOT}/systems/${code}/proxy`;
  return { endpoint, ...makeHttp(webClient(endpoint)) };
}

export const UC = "usercenter";
