/**
 * 导航：一级按平台放顶部，二级放左侧（可收缩）。
 *
 * ★ 显不显示只是体验，权限在服务端。各平台的可见条件沿用原来的规则：
 *   技能 / MCP / 模型是用户中心里的独立应用，连得上（在它的可访问范围内）才显示。
 */
import type { IconName } from "@/components/Icon";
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
  /** 高亮：前缀匹配（/agents/xxx 也高亮「智能体」） */
  match: (path: string) => boolean;
  visible?: (a: Access) => boolean;
}

export interface Platform {
  id: PlatformId;
  label: string;
  icon: IconName;
  visible: (a: Access) => boolean;
  /**
   * 放不放在顶部一级菜单：不给 = 放。给了且为 false 的收进「更多」——普通员工每天只用对话和知识库，
   * MCP、模型、凭据这些是开发和管理的概念，摆在一级是噪音（产品走查 2026-12-17 #9）。
   */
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
      // 本机 CLI：配对自己的电脑（agent-platform/doc/design/device-cli-design.html §2.2）
      { href: "/devices", icon: "laptop", label: "我的设备", match: under("/devices") },
      { href: "/me", icon: "user", label: "个性化", match: under("/me") },
    ],
  },
  {
    id: "kb",
    label: "知识库",
    icon: "book",
    // 任何人都能建知识集、查阅公有的知识库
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
      { href: "/models/calls", icon: "list", label: "调用记录", match: under("/models/calls") },
      {
        href: "/models/accounts",
        icon: "plug",
        label: "账号",
        match: under("/models/accounts"),
        visible: (a) => !!a.mg?.can_manage,
      },
      {
        // 路径沿用改版前的「客户端 Key」：现在个人 Key、客户端 Key 都在这里管
        href: "/models/client-keys",
        icon: "shield",
        label: "Key 管理",
        match: under("/models/client-keys"),
        visible: (a) => !!a.mg?.can_manage,
      },
    ],
  },
  {
    // 凭据管理（c4-model/agent/credentials/design-credentials.html）：智能体在沙箱里用的密钥和配置。
    // 二级菜单是主体：我的、我是所有者的数字员工、共享（CredentialNav 按接口列出数字员工和共享）
    id: "cred",
    label: "凭据管理",
    icon: "key",
    visible: (a) => can(a.me, "chat:use"),
    primary: (a) => can(a.me, "settings:manage"),
    items: [{ href: "/credentials", icon: "user", label: "我的凭据", match: (p) => p === "/credentials" }],
  },
  {
    // 租户管理员管本租户的地方；平台的事（份额、镜像、定时任务）在运营中心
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

/** 路径属于哪个平台：没有专属前缀的（首页、对话、智能体、个性化）都在智能平台 */
export function platformOf(path: string): PlatformId {
  for (const [prefix, id] of PREFIX) if (under(prefix)(path)) return id;
  return "ai";
}

export function visibleItems(p: Platform, a: Access): NavItem[] {
  return p.items.filter((it) => !it.visible || it.visible(a));
}

/** 顶部点平台时去哪：智能平台是首页（输入框），其余是第一个能看到的二级菜单 */
export function platformHome(p: Platform, a: Access): string {
  if (p.id === "ai") return "/";
  return visibleItems(p, a)[0]?.href ?? "/";
}

/** 编辑智能体时左侧菜单默认收起，把宽度让给「配置 + 调试预览」 */
export function isEditorPath(path: string): boolean {
  return /^\/agents\/[^/]+$/.test(path);
}
