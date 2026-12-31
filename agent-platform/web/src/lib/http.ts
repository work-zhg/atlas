import type { paths as Agent } from "@atlas/api-types/agent";
import type { paths as Knowledge } from "@atlas/api-types/knowledge";
import type { paths as McpGateway } from "@atlas/api-types/mcpgateway";
import type { paths as Message } from "@atlas/api-types/message";
import type { paths as ModelGateway } from "@atlas/api-types/modelgateway";
import type { paths as Skill } from "@atlas/api-types/skill";
import { goLogin, typedHttp, webClient } from "@atlas/web-core";

export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://127.0.0.1:8000";
export const SKILL_API_BASE =
  process.env.NEXT_PUBLIC_SKILL_API_BASE ?? "http://127.0.0.1:8020";
const KNOWLEDGE_API_BASE =
  process.env.NEXT_PUBLIC_KNOWLEDGE_API_BASE ?? "http://127.0.0.1:8050";
export const MCP_GATEWAY_API_BASE =
  process.env.NEXT_PUBLIC_MCP_GATEWAY_API_BASE ?? "http://127.0.0.1:8070";
export const MODEL_GATEWAY_API_BASE =
  process.env.NEXT_PUBLIC_MODEL_GATEWAY_API_BASE ?? "http://127.0.0.1:8090";
export const MESSAGE_UI_BASE = process.env.NEXT_PUBLIC_MESSAGE_UI_BASE ?? "/message-ui";
const MESSAGE_API_BASE = process.env.NEXT_PUBLIC_MESSAGE_API_BASE ?? "http://127.0.0.1:8170";

export const atlasClient = webClient(API_BASE, { onSignedOut: goLogin });

export const http = typedHttp<Agent>(atlasClient);
export const skillHttp = typedHttp<Skill>(webClient(SKILL_API_BASE, { onSignedOut: goLogin }));
export const knowledgeHttp = typedHttp<Knowledge>(webClient(KNOWLEDGE_API_BASE, { onSignedOut: goLogin }));
export const mcpGatewayHttp = typedHttp<McpGateway>(webClient(MCP_GATEWAY_API_BASE, { onSignedOut: goLogin }));
export const modelGatewayHttp = typedHttp<ModelGateway>(webClient(MODEL_GATEWAY_API_BASE, { onSignedOut: goLogin }));
export const messageHttp = typedHttp<Message>(webClient(MESSAGE_API_BASE, { onSignedOut: goLogin }));
