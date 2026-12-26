import { type IconName } from "@atlas/ui";
import type { GwMe } from "@/api/mcp-gateway";
import type { MgMe } from "@/api/model-gateway";
import type { SkMe } from "@/api/skill-types";
import { can, type Me } from "@/lib/session";

export type PlatformId = "ai" | "kb" | "skills" | "mcp" | "models" | "cred" | "sys";

export interface Access {
  me?: Me;
  sk?: SkMe;
  gw?: GwMe;
  mg?: MgMe;
}

export interface NavItem {
  href: string;
  icon: IconName;
  label: string;
  match: (path: string) => boolean;
  visible?: (a: Access) => boolean;
}

export interface Platform {
  id: PlatformId;
  label: string;
  icon: IconName;
  visible: (a: Access) => boolean;
  primary?: (a: Access) => boolean;
  items: NavItem[];
}

const under = (prefix: string) => (p: string) => p === prefix || p.startsWith(`${prefix}/`);

export const PLATFORMS: Platform[] = [
  {
    id: "ai",
    label: "智能平台",
    icon: "zap",
    visible: (a) => can(a.me, "chat:use"),
    items: [
      { href: "/agents", icon: "bot", label: "智能体", match: under("/agents") },
      { href: "/workspace", icon: "folder", label: "工作空间", match: under("/workspace") },
      { href: "/devices", icon: "laptop", label: "我的设备", match: under("/devices") },
      { href: "/me", icon: "user", label: "个性化", match: under("/me") },
    ],
  },
  {
    id: "kb",
    label: "知识库",
    icon: "book",
    visible: () => true,
    items: [
      { href: "/knowledge", icon: "book", label: "知识集", match: under("/knowledge") },
    ],
  },
  {
    id: "skills",
    label: "技能",
    icon: "spark",
    visible: (a) => !!a.sk,
    primary: (a) => !!a.sk?.can_review || can(a.me, "settings:manage"),
    items: [
      { href: "/skills", icon: "grid", label: "技能广场", match: (p) => p === "/skills" },
      { href: "/skills/market", icon: "store", label: "技能市场", match: under("/skills/market") },
      { href: "/skills/mine", icon: "upload", label: "我上传的", match: under("/skills/mine") },
      {
        href: "/skills/review",
        icon: "shield",
        label: "待审查",
        match: under("/skills/review"),
        visible: (a) => !!a.sk?.can_review,
      },
    ],
  },
  {
    id: "mcp",
    label: "MCP",
    icon: "plug",
    visible: (a) => !!a.gw,
    primary: (a) => !!a.gw?.can_manage,
    items: [
      {
        href: "/mcp",
        icon: "plug",
        label: "服务",
        match: (p) => p === "/mcp" || under("/mcp/services")(p),
      },
      { href: "/mcp/keys", icon: "key", label: "我的 Key", match: under("/mcp/keys") },
      {
        href: "/mcp/agent-keys",
        icon: "bot",
        label: "智能体 Key",
        match: under("/mcp/agent-keys"),
        visible: (a) => !!a.gw?.can_manage,
      },
    ],
  },
  {
    id: "models",
    label: "模型",
    icon: "layers",
    visible: (a) => !!a.mg,
    primary: (a) => !!a.mg?.can_manage,
    items: [
      { href: "/models", icon: "layers", label: "模型", match: (p) => p === "/models" },
      { href: "/models/market", icon: "grid", label: "模型市场", match: under("/models/market") },
      { href: "/models/keys", icon: "key", label: "我的 Key", match: under("/models/keys") },
      {
        href: "/models/accounts",
        icon: "plug",
        label: "账号",
        match: under("/models/accounts"),
        visible: (a) => !!a.mg?.can_manage,
      },
      {
        href: "/models/client-keys",
        icon: "shield",
        label: "Key 管理",
        match: under("/models/client-keys"),
        visible: (a) => !!a.mg?.can_manage,
      },
    ],
  },
  {
    id: "cred",
    label: "凭据管理",
    icon: "key",
    visible: (a) => can(a.me, "chat:use"),
    primary: (a) => can(a.me, "settings:manage"),
    items: [{ href: "/credentials", icon: "user", label: "我的凭据", match: (p) => p === "/credentials" }],
  },
  {
    id: "sys",
    label: "设置",
    icon: "sliders",
    visible: (a) => can(a.me, "settings:manage"),
    items: [
      { href: "/settings", icon: "star", label: "企业设置", match: (p) => p === "/settings" },
      { href: "/settings/configs", icon: "sliders", label: "配置项", match: under("/settings/configs") },
    ],
  },
];

const PREFIX: [string, PlatformId][] = [
  ["/knowledge", "kb"],
  ["/skills", "skills"],
  ["/mcp", "mcp"],
  ["/models", "models"],
  ["/credentials", "cred"],
  ["/settings", "sys"],
];

export function platformOf(path: string): PlatformId {
  for (const [prefix, id] of PREFIX) if (under(prefix)(path)) return id;
  return "ai";
}

export function visibleItems(p: Platform, a: Access): NavItem[] {
  return p.items.filter((it) => !it.visible || it.visible(a));
}

export function platformHome(p: Platform, a: Access): string {
  if (p.id === "ai") return "/";
  return visibleItems(p, a)[0]?.href ?? "/";
}

export function isEditorPath(path: string): boolean {
  return /^\/agents\/[^/]+$/.test(path);
}
