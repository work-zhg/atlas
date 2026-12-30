import type { Capability } from "@atlas/api-types/opscenter";
import type { IconName } from "@atlas/ui";

import { t } from "./i18n";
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
    title: t("common.opsCenter"),
    icon: "building",
    menus: [
      {
        label: t("common.organizations"),
        icon: "building",
        pages: [
          { system: "opscenter", href: "/tenants", label: t("nav.organizations"), icon: "building", allowed: tenants },
          { system: "opscenter", href: "/signup", label: t("nav.signup"), icon: "userPlus", allowed: tenants },
          { system: "opscenter", href: "/template", label: t("nav.template"), icon: "file", allowed: template },
        ],
      },
      {
        label: t("nav.agentPlatform"),
        icon: "zap",
        pages: [
          { system: "modelgateway", href: "/market", label: t("nav.modelMarket"), icon: "layers" },
          { system: "skill", href: "/market", label: t("nav.skillMarket"), icon: "spark" },
          { system: "atlas", href: "/templates", label: t("nav.sandboxTemplates"), icon: "box" },
          { system: "memory", href: "/scopes", label: t("nav.memoryScopes"), icon: "brain" },
        ],
      },
      {
        label: t("common.dataPlatform"),
        icon: "database",
        pages: [{ system: "dataplatform", href: "/runs", label: t("nav.dataRuns"), icon: "database" }],
      },
      {
        label: t("nav.system"),
        icon: "sliders",
        pages: [
          { system: "usercenter", href: "/apps", label: t("nav.apps"), icon: "grid" },
          { system: "kms", href: "/keys", label: t("nav.keys"), icon: "key" },
          { system: "opscenter", href: "/params", label: t("nav.params"), icon: "sliders", allowed: anySystem("settings") },
          { system: "opscenter", href: "/jobs", label: t("nav.jobs"), icon: "timer", allowed: anySystem("jobs") },
          { system: "opscenter", href: "/audit", label: t("nav.audit"), icon: "scroll", allowed: audit },
        ],
      },
    ],
  },
  {
    id: "monitoring",
    title: t("common.monitoring"),
    icon: "alert",
    menus: [
      {
        label: t("nav.alerting"),
        icon: "alert",
        pages: [
          { system: "monitoring", href: "/alerts", label: t("nav.alerts"), icon: "alert" },
          { system: "monitoring", href: "/configs", label: t("nav.alertRules"), icon: "gauge" },
          { system: "monitoring", href: "/channels", label: t("nav.channels"), icon: "send" },
          { system: "monitoring", href: "/usage", label: t("nav.businessAlerts"), icon: "building" },
        ],
      },
      {
        label: t("nav.logs"),
        icon: "scroll",
        pages: [{ system: "logquery", href: "/search", label: t("nav.logSearch"), icon: "scroll" }],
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
