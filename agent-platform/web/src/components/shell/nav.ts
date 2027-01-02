import { type IconName } from "@atlas/ui";
import { t } from "@/i18n";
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
  tasksWaiting?: number;
  skillsForMe?: number;
  skillsToReview?: number;
  servicesFailing?: number;
}

export interface NavItem {
  href: string;
  icon: IconName;
  label: string;
  match: (path: string) => boolean;
  visible?: (a: Access) => boolean;
  badge?: (a: Access) => number | undefined;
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

const MY_SKILLS = ["/skills/mine", "/skills/upload", "/skills/improve"];

export const PLATFORMS: Platform[] = [
  {
    id: "ai",
    label: t("nav.agentPlatform"),
    icon: "zap",
    visible: (a) => can(a.me, "chat:use"),
    items: [
      { href: "/agents", icon: "bot", label: t("common.agents"), match: under("/agents") },
      { href: "/tasks", icon: "clock", label: t("task.title"), match: under("/tasks"), badge: (a) => a.tasksWaiting },
      { href: "/workspace", icon: "folder", label: t("workspace.title"), match: under("/workspace") },
      { href: "/devices", icon: "laptop", label: t("nav.myDevices"), match: under("/devices") },
      { href: "/me", icon: "user", label: t("me.personalization"), match: under("/me") },
    ],
  },
  {
    id: "kb",
    label: t("common.knowledgeBases"),
    icon: "book",
    visible: () => true,
    items: [
      { href: "/knowledge", icon: "book", label: t("nav.knowledge"), match: under("/knowledge") },
    ],
  },
  {
    id: "skills",
    label: t("common.skills"),
    icon: "spark",
    visible: (a) => !!a.sk,
    primary: (a) => !!a.sk?.can_review || can(a.me, "settings:manage"),
    items: [
      { href: "/skills", icon: "grid", label: t("nav.skillPlaza"), match: (p) => p === "/skills" },
      { href: "/skills/market", icon: "store", label: t("nav.skillMarket"), match: under("/skills/market") },
      { href: "/skills/mine", icon: "upload", label: t("nav.myUploads"), match: (p) => MY_SKILLS.some((at) => under(at)(p)), badge: (a) => a.skillsForMe },
      {
        href: "/skills/review",
        icon: "shield",
        label: t("nav.toReview"),
        match: under("/skills/review"),
        visible: (a) => !!a.sk?.can_review,
        badge: (a) => a.skillsToReview,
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
        label: t("nav.services"),
        match: (p) => under("/mcp")(p) && !under("/mcp/keys")(p),
        badge: (a) => a.servicesFailing,
      },
      { href: "/mcp/keys", icon: "key", label: "API Key", match: under("/mcp/keys") },
    ],
  },
  {
    id: "models",
    label: t("common.models"),
    icon: "layers",
    visible: (a) => !!a.mg,
    primary: (a) => !!a.mg?.can_manage,
    items: [
      { href: "/models", icon: "layers", label: t("common.models"), match: (p) => p === "/models" },
      { href: "/models/market", icon: "grid", label: t("nav.modelMarket"), match: under("/models/market") },
      { href: "/models/keys", icon: "key", label: t("nav.myKeys"), match: under("/models/keys") },
      {
        href: "/models/accounts",
        icon: "plug",
        label: t("common.accounts"),
        match: under("/models/accounts"),
        visible: (a) => !!a.mg?.can_manage,
      },
      {
        href: "/models/client-keys",
        icon: "shield",
        label: t("nav.keyManagement"),
        match: under("/models/client-keys"),
        visible: (a) => !!a.mg?.can_manage,
      },
    ],
  },
  {
    id: "cred",
    label: t("nav.credentialManagement"),
    icon: "key",
    visible: (a) => can(a.me, "chat:use"),
    primary: (a) => can(a.me, "settings:manage"),
    items: [{ href: "/credentials", icon: "user", label: t("nav.myCredentials"), match: (p) => p === "/credentials" }],
  },
  {
    id: "sys",
    label: t("common.settings"),
    icon: "sliders",
    visible: (a) => can(a.me, "settings:manage"),
    items: [
      { href: "/settings", icon: "star", label: t("settings.title"), match: (p) => p === "/settings" },
      { href: "/settings/configs", icon: "sliders", label: t("settings.configs"), match: under("/settings/configs") },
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
  return /^\/agents\/[^/]+$/.test(path) || /^\/tasks\/(new|[^/]+\/edit)$/.test(path);
}
