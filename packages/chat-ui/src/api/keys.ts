/**
 * Query key 工厂 —— 所有 key 从这里出，避免各处手拼字符串导致 invalidate 打空。
 *
 * 层级设计成前缀可失效：invalidate(qk.threads.all) 会连带失效列表和详情。
 */
export const qk = {
  models: ["models"] as const,
  tools: ["tools"] as const,
  knowledgeSets: ["knowledge-sets"] as const,

  agents: {
    all: ["agents"] as const,
    list: (status?: string) => ["agents", "list", status ?? "all"] as const,
    detail: (id: string) => ["agents", "detail", id] as const,
    versions: (id: string) => ["agents", "versions", id] as const,
  },

  threads: {
    all: ["threads"] as const,
    list: (agentId?: string) => ["threads", "list", agentId ?? "all"] as const,
    detail: (id: string) => ["threads", "detail", id] as const,
    batch: (ids: string[]) => ["threads", "batch", ...ids] as const,
    messages: (id: string) => ["threads", "messages", id] as const,
    feedback: (id: string) => ["threads", "feedback", id] as const,
  },

  /** 技能 / MCP。运行时视图（引用、用量、MCP 当前定义）与技能应用视图分开缓存 */
  catalog: {
    skills: ["catalog", "skills"] as const,
    skillRefs: (slug: string) => ["catalog", "skills", "refs", slug] as const,
    skillUsage: (days: number) => ["catalog", "skills", "usage", days] as const,
    mcp: ["catalog", "mcp"] as const,
    mcpServer: (name: string) => ["catalog", "mcp", name] as const,
  },
  /** 技能应用（atlas-skill）的管理端 */
  skillApp: {
    me: ["skill-app", "me"] as const,
    skills: ["skill-app", "skills"] as const,
    /** 在 skills 下面：上传、审查、改状态后一起刷新 */
    skill: (slug: string) => ["skill-app", "skills", slug] as const,
    file: (key: string) => ["skill-app", "file", key] as const,
    audit: (targetId: string) => ["skill-app", "audit", targetId] as const,
  },

  /** 浏览器（c4-model/agent/browser/design-browser.html）：会话的浏览器在不在跑、我的登录 */
  browser: {
    status: (threadId: string) => ["browser", "status", threadId] as const,
    logins: ["browser", "logins"] as const,
  },

  runs: {
    all: ["runs"] as const,
    detail: (id: string) => ["runs", "detail", id] as const,
    trace: (id: string) => ["runs", "trace", id] as const,
    /** 按审批 id 分键：新审批到来时必须重新查库，不能拿同一 run 上次的缓存结论。 */
    approvals: (runId: string, approvalId: string) =>
      ["runs", "approvals", runId, approvalId] as const,
  },
} as const;
