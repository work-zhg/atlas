/**
 * 运营中心自己的导航：一级放顶部，二级放左侧。
 *
 * ★ 这里只有跨系统的事：租户、自助注册、初始化总览、接入的系统、运营审计。某一个系统自己的
 *   （市场、模板、份额、系统参数、任务……）在它自己的运营应用里，归它的团队
 *   （c4-model/opscenter/design-opscenter.html）。
 * ★ 按模块显示：没有这个模块只读以上级别的菜单不显示。能看但不能改的，按钮置灰、不隐藏（各页面按级别判）。
 */
import { type Access, isUnder, type NavLink, OPSCENTER, TENANT_MODULE } from "@atlas/ops-ui";
import type { IconName } from "@atlas/ui";

interface Item extends NavLink {
  /** 谁能看到：不给 = 进得了运营中心的都能看 */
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
      // 只有运营中心自己的：各系统的地址、开通默认值
      { href: "/params", icon: "sliders", label: "系统参数", visible: (acc) => acc.read(acc.moduleOf(OPSCENTER)) },
    ],
  },
  {
    // 运营人员、角色、模块授权都在用户中心里管（系统租户的管理员）；这里只剩运营审计
    label: "运营",
    icon: "shield",
    items: [{ href: "/audit", icon: "scroll", label: "运营审计", visible: (acc) => acc.canAudit }],
  },
];

/** 这个人看得到的菜单；没有能看的那一组不要 */
export function visibleGroups(acc: Access): Group[] {
  return GROUPS.map((g) => ({ ...g, items: g.items.filter((i) => i.visible?.(acc) ?? true) })).filter((g) => g.items.length > 0);
}

/** 路径属于哪一组（详情页按前缀归到列表项）；不在导航里的归第一组 */
export function groupOf(groups: Group[], path: string): Group {
  return groups.find((g) => g.items.some((i) => isUnder(i.href, path))) ?? groups[0]!;
}
