import type { HostKind, Instance, LinkState, MemberRow, Role } from "./types";

/** 实例类型的标志色和缩写（原型 coderepo.html 的 KINDS）。 */
export const KIND_LOOK: Record<HostKind, { logo: string; color: string }> = {
  gitlab: { logo: "GL", color: "#fc6d26" },
  github: { logo: "GH", color: "#24292f" },
  gitea: { logo: "GT", color: "#609926" },
};

export const ACCOUNT_STATE: Record<LinkState, { text: string; color: string }> = {
  linked: { text: "已关联", color: "success" },
  invited: { text: "已邀请，等对方接受", color: "processing" },
  rejected: { text: "已否认", color: "default" },
};

export function roleOf(roles: Role[], key: string | null | undefined): Role | undefined {
  return roles.find((r) => r.key === key);
}

/** 角色用实例原生叫法：中文名 + 英文名 */
export function roleText(roles: Role[], key: string | null | undefined): string {
  if (!key) return "—";
  const r = roleOf(roles, key);
  return r ? `${r.name} ${r.en}` : key;
}

export function sourceText(m: MemberRow): string {
  if (m.source === "direct") return "直接授权";
  if (m.source === "shared") return `共享自群组 ${m.source_path ?? ""}`;
  return m.source_path ? `继承自 ${m.source_path}` : "实例上的其他设置";
}

export function fmtDate(v: string | null | undefined): string {
  if (!v) return "—";
  return v.slice(0, 10);
}

export function fmtTime(v: string | null | undefined): string {
  if (!v) return "—";
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return v;
  return d.toLocaleString("zh-CN", { hour12: false });
}

/** 在实例上打开这个项目 / 群组 */
export function projectUrl(instance: Instance, path: string, webUrl?: string): string {
  return webUrl || `${instance.base_url}/${path}`;
}

/** 到期选项：N 天后的日期 */
export function daysLater(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}
