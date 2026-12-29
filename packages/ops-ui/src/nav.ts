import type { Capability } from "@atlas/api-types/opscenter";
import type { IconName } from "@atlas/ui";

import { OPSCENTER } from "./links";
import { type Access, TENANT_MODULE, withCapability } from "./session";
import type { SystemInfo } from "./types";

type Allowed = (acc: Access, systems: SystemInfo[]) => boolean;

export interface NavPage {
  system: string;
  href: string;
  label: string;
  icon: IconName;
  allowed?: Allowed;
}

export interface NavMenu {
  label: string;
  icon: IconName;
  pages: NavPage[];
}

export interface OpsConsole {
  id: string;
  title: string;
  icon: IconName;
  menus: NavMenu[];
}

const tenants: Allowed = (acc) => acc.read(TENANT_MODULE);
const audit: Allowed = (acc) => acc.canAudit;
const anySystem =
  (cap: Capability): Allowed =>
  (acc, systems) =>
    withCapability(systems, cap).some((s) => acc.read(s.module));

const template: Allowed = (acc, systems) =>
  tenants(acc, systems) &&
  (["modelgateway", "atlas"].some((s) => acc.read(acc.moduleOf(s))) || anySystem("capacity")(acc, systems));

export const CONSOLES: OpsConsole[] = [
  {
    id: OPSCENTER,
    title: "运营中心",
    icon: "building",
    menus: [
      {
        label: "企业",
        icon: "building",
        pages: [
          { system: "opscenter", href: "/tenants", label: "企业列表", icon: "building", allowed: tenants },
          { system: "opscenter", href: "/signup", label: "自助注册", icon: "userPlus", allowed: tenants },
          { system: "opscenter", href: "/template", label: "开通模板", icon: "file", allowed: template },
        ],
      },
      {
        label: "智能平台",
        icon: "zap",
        pages: [
          { system: "modelgateway", href: "/market", label: "模型市场", icon: "layers" },
          { system: "skill", href: "/market", label: "技能市场", icon: "spark" },
          { system: "atlas", href: "/templates", label: "沙箱模板", icon: "box" },
          { system: "memory", href: "/scopes", label: "记忆作用域", icon: "brain" },
        ],
      },
      {
        label: "数据平台",
        icon: "database",
        pages: [{ system: "dataplatform", href: "/runs", label: "数据任务", icon: "database" }],
      },
      {
        label: "系统",
        icon: "sliders",
        pages: [
          { system: "usercenter", href: "/apps", label: "应用管理", icon: "grid" },
          { system: "kms", href: "/keys", label: "密钥管理", icon: "key" },
          { system: "opscenter", href: "/params", label: "系统参数", icon: "sliders", allowed: anySystem("settings") },
          { system: "opscenter", href: "/jobs", label: "系统任务", icon: "timer", allowed: anySystem("jobs") },
          { system: "opscenter", href: "/audit", label: "操作审计", icon: "scroll", allowed: audit },
        ],
      },
    ],
  },
  {
    id: "monitoring",
    title: "监控告警",
    icon: "alert",
    menus: [
      {
        label: "告警",
        icon: "alert",
        pages: [
          { system: "monitoring", href: "/alerts", label: "告警列表", icon: "alert" },
          { system: "monitoring", href: "/configs", label: "告警规则", icon: "gauge" },
          { system: "monitoring", href: "/channels", label: "通知渠道", icon: "send" },
        ],
      },
      {
        label: "日志",
        icon: "scroll",
        pages: [{ system: "logquery", href: "/search", label: "日志查询", icon: "scroll" }],
      },
    ],
  },
];

export const consoleOf = (system: string): OpsConsole =>
  CONSOLES.find((c) => c.menus.some((m) => m.pages.some((p) => p.system === system)))!;

export const isAllowed = (page: NavPage, acc: Access, systems: SystemInfo[]): boolean =>
  systems.some((s) => s.code === page.system) && (page.allowed ? page.allowed(acc, systems) : acc.read(acc.moduleOf(page.system)));

export function visibleMenus(console: OpsConsole, acc: Access, systems: SystemInfo[]): NavMenu[] {
  return console.menus
    .map((m) => ({ ...m, pages: m.pages.filter((p) => isAllowed(p, acc, systems)) }))
    .filter((m) => m.pages.length > 0);
}
