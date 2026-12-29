import { date } from "@atlas/ui";

import { t } from "@/i18n";
import type { HostKind, Instance, LinkState, MemberRow, Role } from "./types";

export const KIND_LOOK: Record<HostKind, { logo: string; color: string }> = {
  gitlab: { logo: "GL", color: "#fc6d26" },
  github: { logo: "GH", color: "#24292f" },
  gitea: { logo: "GT", color: "#609926" },
};

export const ACCOUNT_STATE: Record<LinkState, { text: string; color: string }> = {
  linked: { text: t("account.linked"), color: "success" },
  invited: { text: t("link.invited"), color: "processing" },
  rejected: { text: t("link.denied"), color: "default" },
};

export function roleOf(roles: Role[], key: string | null | undefined): Role | undefined {
  return roles.find((r) => r.key === key);
}

export function roleText(roles: Role[], key: string | null | undefined): string {
  if (!key) return "—";
  const r = roleOf(roles, key);
  return r ? `${r.name} ${r.en}` : key;
}

export function sourceText(m: MemberRow): string {
  if (m.source === "direct") return t("source.direct");
  if (m.source === "shared") return t("source.shared", { path: m.source_path ?? "" });
  return m.source_path ? t("source.inherited", { path: m.source_path }) : t("source.other");
}

export function projectUrl(instance: Instance, path: string, webUrl?: string): string {
  return webUrl || `${instance.base_url}/${path}`;
}

export function daysLater(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return date(d.toISOString());
}
