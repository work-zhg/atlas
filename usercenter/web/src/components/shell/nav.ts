import { type IconName } from "@atlas/ui";
import { t } from "@/i18n";
import type { Me, MenuNode } from "@/lib/types";

export type PlatformId = "org" | "perm" | "apps" | "me";

export interface Access {
  menus: Set<string>;
  permissions: Set<string>;
}

export interface NavItem {
  href: string;
  icon: IconName;
  label: string;
  match: (path: string) => boolean;
  visible: (a: Access) => boolean;
  open?: boolean;
}

export interface Platform {
  id: PlatformId;
  label: string;
  icon: IconName;
  items: NavItem[];
}

const under = (prefix: string) => (p: string) => p === prefix || p.startsWith(`${prefix}/`);
const menu = (code: string) => (a: Access) => a.menus.has(code);
const perm = (op: string) => (a: Access) => a.permissions.has(op);
const always = () => true;

export const PLATFORMS: Platform[] = [
  {
    id: "org",
    label: t("grant.org"),
    icon: "sitemap",
    items: [
      { href: "/org", icon: "sitemap", label: t("org.title"), match: under("/org"), visible: menu("org") },
      { href: "/users", icon: "users", label: t("grant.people"), match: under("/users"), visible: menu("users") },
      { href: "/digital", icon: "bot", label: t("common.digitalEmployees"), match: under("/digital"), visible: menu("users") },
    ],
  },
  {
    id: "perm",
    label: t("common.permissions"),
    icon: "shield",
    items: [
      { href: "/perm/roles", icon: "badge", label: t("role.title"), match: under("/perm/roles"), visible: perm("role:view") },
      { href: "/perm/positions", icon: "briefcase", label: t("position.title"), match: under("/perm/positions"), visible: perm("position:view") },
      { href: "/perm/data", icon: "database", label: t("data.title"), match: under("/perm/data"), visible: perm("data:view"), open: true },
      { href: "/perm/grants", icon: "shield", label: t("grant.title"), match: under("/perm/grants"), visible: perm("grant:view") },
    ],
  },
  {
    id: "me",
    label: t("common.profile"),
    icon: "user",
    items: [
      { href: "/me", icon: "user", label: t("me.profile"), match: (p) => p === "/me", visible: always },
    ],
  },
];

function menuCodes(nodes: MenuNode[]): string[] {
  return nodes.flatMap((n) => (n.children ? menuCodes(n.children) : n.code ? [n.code] : []));
}

export function accessOf(me: Me): Access {
  return { menus: new Set(menuCodes(me.menus)), permissions: new Set(me.permissions) };
}

export function visibleItems(p: Platform, a: Access): NavItem[] {
  return p.items.filter((it) => it.visible(a));
}

export function visiblePlatforms(a: Access): Platform[] {
  return PLATFORMS.filter((p) => visibleItems(p, a).length > 0);
}

export function itemOf(path: string): { platform: Platform; item: NavItem } | undefined {
  for (const platform of PLATFORMS) {
    const item = platform.items.find((it) => it.match(path));
    if (item) return { platform, item };
  }
  return undefined;
}

export function platformHome(p: Platform, a: Access): string {
  return visibleItems(p, a)[0]?.href ?? "/me";
}

export function landingPath(me: Me): string {
  const a = accessOf(me);
  const first = visiblePlatforms(a)[0];
  return first ? platformHome(first, a) : "/me";
}

export function allowed(path: string, a: Access): boolean {
  const hit = itemOf(path);
  return !hit || !!hit.item.open || hit.item.visible(a);
}
