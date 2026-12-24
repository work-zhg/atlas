/** 沙箱模板、新企业的默认内容：由后端的接口说明生成（@atlas/api-types），这里只给页面里用的叫法 */
export type {
  GeneralAgentTemplate,
  McpServiceSpec as McpServiceDraft,
  /** 比草稿多一个 secret_tail：读出来时只给密钥末 4 位 */
  McpServiceView as McpService,
  McpToolSpec as McpTool,
  TemplateOut as SandboxTemplate,
} from "@atlas/api-types/agent";
