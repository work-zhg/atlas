/**
 * 请求的唯一出口：Atlas 自己和它直连的几个服务各在哪。
 * 登录、CSRF、令牌过期重放、错误转成 ApiError 都在 @atlas/web-core；返回值、请求体的类型按路径从
 * 后端的接口说明推出来（@atlas/api-types），调用处不用写。
 */
import type { paths as Agent } from "@atlas/api-types/agent";
import type { paths as Knowledge } from "@atlas/api-types/knowledge";
import type { paths as McpGateway } from "@atlas/api-types/mcpgateway";
import type { paths as ModelGateway } from "@atlas/api-types/modelgateway";
import type { paths as Skill } from "@atlas/api-types/skill";
import { typedHttp, webClient } from "@atlas/web-core";

/** 部署子路径（与 next.config 的 basePath 一致）。原生 <a href> / window.open 不会自动加，要手动拼。 */
export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://127.0.0.1:8000";
/**
 * 技能应用（atlas-skill：技能的上传、审查、发布、下架；用户中心里的独立应用）。浏览器直连它
 * （权限设计 §9）；部署时经 API 网关走同源路径（/skill），登录 Cookie 才会带上。
 */
export const SKILL_API_BASE =
  process.env.NEXT_PUBLIC_SKILL_API_BASE ?? "http://127.0.0.1:8020";
/** 知识库服务（atlas-knowledge，doc/atlas-rag-design.html）。同样浏览器直连、经网关同源。 */
const KNOWLEDGE_API_BASE =
  process.env.NEXT_PUBLIC_KNOWLEDGE_API_BASE ?? "http://127.0.0.1:8050";
/**
 * MCP 网关（atlas-mcpgateway，doc/mcp-design.html 第二版）的管理端接口：服务、复核、API Key、
 * 授权、访问日志。同样浏览器直连、经网关同源（/mcp）。
 */
export const MCP_GATEWAY_API_BASE =
  process.env.NEXT_PUBLIC_MCP_GATEWAY_API_BASE ?? "http://127.0.0.1:8070";
/**
 * 模型管理平台（atlas-modelgateway，agent-platform/doc/design/model-design.html）的管理端接口：
 * 模型、授权、API Key。同样浏览器直连、经网关同源（/model）。
 */
export const MODEL_GATEWAY_API_BASE =
  process.env.NEXT_PUBLIC_MODEL_GATEWAY_API_BASE ?? "http://127.0.0.1:8090";

/** 注入给对话组件（AtlasClientProvider） */
export const atlasClient = webClient(API_BASE);

export const http = typedHttp<Agent>(atlasClient);
/** 技能应用（atlas-skill） */
export const skillHttp = typedHttp<Skill>(webClient(SKILL_API_BASE));
/** 知识库服务（atlas-knowledge） */
export const knowledgeHttp = typedHttp<Knowledge>(webClient(KNOWLEDGE_API_BASE));
/** MCP 网关的管理端接口 */
export const mcpGatewayHttp = typedHttp<McpGateway>(webClient(MCP_GATEWAY_API_BASE));
/** 模型平台的管理端接口 */
export const modelGatewayHttp = typedHttp<ModelGateway>(webClient(MODEL_GATEWAY_API_BASE));
