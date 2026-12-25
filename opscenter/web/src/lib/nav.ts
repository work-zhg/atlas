import { type Access, isUnder, type NavLink, OPSCENTER, TENANT_MODULE } from "@atlas/ops-ui";
import type { IconName } from "@atlas/ui";

interface Item extends NavLink {
  visible?: (acc: Access) => boolean;
}

export interface Group {
  label: string;
  icon: IconName;
  items: Item[];
}

const tenants = (acc: Access) => acc.read(TENANT_MODULE);

const GROUPS: Group[] = [
  {
    label: "租户",
    icon: "building",
    items: [
      { href: "/tenants", icon: "building", label: "租户", visible: tenants },
      { href: "/signup", icon: "userPlus", label: "自助注册", visible: tenants },
      { href: "/setup", icon: "spark", label: "新租户初始化", visible: tenants },
    ],
  },
  {
    label: "系统",
    icon: "server",
    items: [
      { href: "/systems", icon: "server", label: "接入的系统" },
      { href: "/params", icon: "sliders", label: "系统参数", visible: (acc) => acc.read(acc.moduleOf(OPSCENTER)) },
    ],
  },
  {
    label: "运营",
    icon: "shield",
    items: [{ href: "/audit", icon: "scroll", label: "运营审计", visible: (acc) => acc.canAudit }],
  },
];

export function visibleGroups(acc: Access): Group[] {
  return GROUPS.map((g) => ({ ...g, items: g.items.filter((i) => i.visible?.(acc) ?? true) })).filter((g) => g.items.length > 0);
}

export function groupOf(groups: Group[], path: string): Group {
  return groups.find((g) => g.items.some((i) => isUnder(i.href, path))) ?? groups[0]!;
}
