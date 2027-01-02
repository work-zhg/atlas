import { clauses } from "@atlas/web-core";

import type { GwManage, GwService } from "@/api/mcp-gateway";
import { t } from "@/i18n";
import { reachOfService, scopeText } from "./words";

export interface ServiceStatus {
  tag: { label: string; color?: string };
  text?: string;
  warn?: boolean;
  action: string;
  href: string;
  order: number;
}

const DRAFT = { label: t("common.draft") };
const OFF = { label: t("common.disabled") };
const ON = { label: t("common.enabled"), color: "success" };
const FAILING = { label: t("mcp.failing"), color: "error" };

export function tagOf(service: GwService): ServiceStatus["tag"] {
  if (service.status === "draft") return DRAFT;
  if (service.status === "disabled") return OFF;
  return service.failing ? FAILING : ON;
}

export function newsText({ added, added_off, changed, stopped, removed }: GwManage["news"]): string {
  const said = [
    stopped > 0 && t("mcp.newsStopped", { count: stopped }),
    added > 0 && (added_off > 0 ? t("mcp.newsAddedOff", { count: added, off: added_off }) : t("mcp.newsAdded", { count: added })),
    changed > 0 && t("mcp.newsChanged", { count: changed }),
    removed > 0 && t("mcp.newsRemoved", { count: removed }),
  ];
  return clauses(said.filter((one): one is string => !!one));
}

export const isFailing = (service: GwService) => !!service.manage && service.status === "enabled" && !!service.failing;

export function statusOf(service: GwService, weak: number): ServiceStatus {
  const at = `/mcp/services/${service.name}`;
  const tag = tagOf(service);
  const quiet = { tag, action: t("common.view"), href: at, order: 0 };
  const { manage, failing } = service;
  const scoped = !!scopeText(reachOfService(service));
  if (service.status === "draft")
    return {
      tag,
      text: scoped ? t("mcp.notEnabledYet") : t("mcp.noScopeYet"),
      warn: true,
      action: t("draft.continue"),
      href: `/mcp/connect/${service.name}`,
      order: 2,
    };
  if (service.status === "disabled" || !manage) return quiet;
  if (failing) return { tag, text: failing.text, warn: true, action: t("mcp.fix"), href: `${at}?tab=connection`, order: 3 };
  const news = newsText(manage.news);
  if (news) return { ...quiet, text: news, warn: manage.news.stopped > 0, order: 1 };
  if (!scoped)
    return { tag, text: t("mcp.noScopeYet"), warn: true, action: t("mcp.setUp"), href: `${at}?tab=scope`, order: 1 };
  if (weak > 0)
    return {
      tag,
      text: t("mcp.weakCount", { count: weak }),
      warn: true,
      action: t("description.improve"),
      href: `/mcp/improve/${service.name}`,
      order: 1,
    };
  return quiet;
}
