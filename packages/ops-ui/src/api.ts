/**
 * 请求的唯一出口：经 API 网关的 /opscenter/api/…（各运营应用的页面在自己的 /<系统>-ops-ui，接口都是这一个）；
 * 本地开发走页面自己的 /api（next.config 转给运营服务）。
 * 登录、CSRF、令牌过期重放、错误转成 ApiError 都在 @atlas/web-core；路径和类型来自各服务的接口说明。
 *
 *   api            运营服务自己的接口
 *   opsOf<P>(系统)  某个系统的运营接口：/api/systems/{编码}/proxy/…，运营服务签名后转给那个系统的
 *                  /ops/v1/…。P 是那个系统的接口说明；只有一个系统用的，在它自己的运营应用里起名字
 *
 * ★ 路径里不能有 /ops/ 段：网关对含 /ops/ 段的路径一律 404。
 */
import type { paths as Agent } from "@atlas/api-types/agent";
import type { paths as Knowledge } from "@atlas/api-types/knowledge";
import type { paths as Opscenter } from "@atlas/api-types/opscenter";
import type { paths as UserCenter } from "@atlas/api-types/usercenter";
import { typedHttp, webClient } from "@atlas/web-core";

/** 运营服务接口的同源前缀：经 API 网关是 /opscenter；本地开发不设，走页面自己的 /api。 */
const API_ROOT = `${process.env.NEXT_PUBLIC_API_BASE ?? process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/api`;

export const api = typedHttp<Opscenter, "/api">(webClient(API_ROOT));

/** 某个系统的运营接口的地址：给自己发请求的共享面板（系统参数、定时任务）用 */
export const opsEndpoint = (system: string) => `${API_ROOT}/systems/${system}/proxy`;

export const opsOf = <P extends object>(system: string) => typedHttp<P, "/ops/v1">(webClient(opsEndpoint(system)));

/** 用户中心：企业、应用目录、内置角色 */
export const UC = "usercenter";
export const uc = opsOf<UserCenter>(UC);

/** 有份额的系统（Agent 平台、知识库）：接口一样，份额各有各的几项 */
export const capacityOps = (system: string) =>
  opsOf<{ [K in keyof Agent & keyof Knowledge]: Agent[K] | Knowledge[K] }>(system);
