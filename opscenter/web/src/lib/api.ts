/**
 * 请求的唯一出口：经 API 网关的 /opscenter/api/…（页面在 /opscenter-ui，前后端名字不同）；
 * 本地开发走页面自己的 /api（next.config 转给运营服务）。
 * 登录、CSRF、令牌过期重放、错误转成 ApiError 都在 @atlas/web-core；路径和类型来自各服务的接口说明。
 *
 *   api           运营服务自己的接口
 *   xxxOps(系统)  某个系统的运营接口：/api/systems/{编码}/proxy/…，运营服务签名后转给那个系统的
 *                 /ops/v1/…。编码按能力从系统登记里找（session.ts 的 withCapability）
 *
 * ★ 路径里不能有 /ops/ 段：网关对含 /ops/ 段的路径一律 404。
 */
import type { paths as Agent } from "@atlas/api-types/agent";
import type { paths as DataPlatform } from "@atlas/api-types/dataplatform";
import type { paths as Knowledge } from "@atlas/api-types/knowledge";
import type { paths as Memory } from "@atlas/api-types/memory";
import type { paths as ModelGateway } from "@atlas/api-types/modelgateway";
import type { paths as Opscenter } from "@atlas/api-types/opscenter";
import type { paths as Skill } from "@atlas/api-types/skill";
import type { paths as UserCenter } from "@atlas/api-types/usercenter";
import { typedHttp, webClient } from "@atlas/web-core";

/** 运营服务接口的同源前缀：经 API 网关是 /opscenter；本地开发不设，走页面自己的 /api。 */
const API_ROOT = `${process.env.NEXT_PUBLIC_API_BASE ?? process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/api`;

export const api = typedHttp<Opscenter, "/api">(webClient(API_ROOT));

/** 某个系统的运营接口的地址：给自己发请求的共享面板（系统参数、定时任务）用 */
export const opsEndpoint = (system: string) => `${API_ROOT}/systems/${system}/proxy`;

const opsOf = <P extends object>(system: string) => typedHttp<P, "/ops/v1">(webClient(opsEndpoint(system)));

/** 用户中心：企业、应用目录、内置角色 */
export const UC = "usercenter";
export const uc = opsOf<UserCenter>(UC);

/** Agent 平台：沙箱模板、新企业的默认内容 */
export const agentOps = (system: string) => opsOf<Agent>(system);

/** 有份额的系统（Agent 平台、知识库）：接口一样，份额各有各的几项 */
export const capacityOps = (system: string) =>
  opsOf<{ [K in keyof Agent & keyof Knowledge]: Agent[K] | Knowledge[K] }>(system);

/** 技能市场 */
export const skillOps = (system: string) => opsOf<Skill>(system);

/** 记忆的作用域 */
export const memoryOps = (system: string) => opsOf<Memory>(system);

/** 模型市场、参数写法 */
export const modelOps = (system: string) => opsOf<ModelGateway>(system);

/** 数据平台的同步与加工 */
export const pipelineOps = (system: string) => opsOf<DataPlatform>(system);
