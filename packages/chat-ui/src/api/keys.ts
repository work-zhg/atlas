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

  catalog: {
    skills: ["catalog", "skills"] as const,
    skillRefs: (slug: string) => ["catalog", "skills", "refs", slug] as const,
    skillUsage: (days: number) => ["catalog", "skills", "usage", days] as const,
    mcp: ["catalog", "mcp"] as const,
    mcpServer: (name: string) => ["catalog", "mcp", name] as const,
  },
  skillApp: {
    me: ["skill-app", "me"] as const,
    skills: ["skill-app", "skills"] as const,
    skill: (slug: string) => ["skill-app", "skills", slug] as const,
    market: ["skill-app", "market"] as const,
    file: (key: string) => ["skill-app", "file", key] as const,
    audit: (targetId: string) => ["skill-app", "audit", targetId] as const,
  },

  browser: {
    status: (threadId: string) => ["browser", "status", threadId] as const,
    logins: ["browser", "logins"] as const,
  },

  runs: {
    all: ["runs"] as const,
    detail: (id: string) => ["runs", "detail", id] as const,
    trace: (id: string) => ["runs", "trace", id] as const,
    decisions: (runId: string) => ["runs", "decisions", runId] as const,
    approvals: (runId: string, approvalId: string) =>
      ["runs", "approvals", runId, approvalId] as const,
  },
} as const;
