import type { DraftBrief, SkillSummary } from "@/api/skill-types";
import { t } from "@/i18n";

export interface SkillStatus {
  tag: { label: string; color?: string };
  text?: string;
  tone?: "good" | "warn";
  action: string;
  href?: string;
  order: number;
}

const DRAFT = { label: t("common.draft") };
const PUBLISHED = { label: t("skill.published"), color: "success" };

type DraftSays = Pick<SkillStatus, "tag" | "text" | "tone" | "action">;

function rejected(draft: DraftBrief, who: (id: string) => string): DraftSays {
  return {
    tag: { label: t("draft.rejected"), color: "error" },
    text: t("draft.rejectedBy", { name: who(draft.reviewed_by ?? ""), note: draft.review_note }),
    tone: "warn",
    action: t("common.edit"),
  };
}

function draftSays(draft: DraftBrief, who: (id: string) => string): DraftSays {
  const go = t("draft.continue");
  switch (draft.stage) {
    case "in_review":
      return { tag: { label: t("nav.toReview"), color: "warning" }, text: t("draft.waiting"), action: t("common.view") };
    case "ready":
      return {
        tag: DRAFT,
        text: draft.reviewed_by && !draft.review_note ? t("draft.approvedReady") : t("draft.checkedReady"),
        tone: "good",
        action: go,
      };
    case "risky":
      if (draft.review_note) return rejected(draft, who);
      return { tag: DRAFT, text: t("draft.risksLeft", { count: draft.risk_count }), tone: "warn", action: go };
    case "unfinished":
      if (draft.review_note) return rejected(draft, who);
      return { tag: DRAFT, text: t("draft.unfinishedLeft", { count: draft.unfinished.length }), tone: "warn", action: go };
    default:
      return { tag: DRAFT, text: t("draft.checking"), action: t("common.view") };
  }
}

const RELEASED: Record<string, SkillStatus["tag"]> = {
  published: PUBLISHED,
  disabled: { label: t("common.disabled") },
  revoked: { label: t("skill.unlisted"), color: "error" },
};

export const releasedTag = (status: string) => RELEASED[status] ?? PUBLISHED;

export function statusOf(skill: SkillSummary, who: (id: string) => string, weak: boolean): SkillStatus {
  const { draft, latest } = skill;
  if (draft?.mine) {
    const says = draftSays(draft, who);
    const text = latest && says.text ? t("draft.newVersion", { text: says.text }) : says.text;
    return { ...says, tag: latest ? releasedTag(latest.status) : says.tag, text, href: `/skills/upload/${skill.slug}`, order: 2 };
  }
  const tag = releasedTag(latest?.status ?? "published");
  if (!skill.editable) return { tag, action: t("common.view"), order: 0 };
  if (weak)
    return {
      tag,
      text: t("description.unclear"),
      tone: "warn",
      action: t("description.improve"),
      href: `/skills/improve/${skill.slug}`,
      order: 1,
    };
  return { tag, action: t("market.update"), href: `/skills/upload/${skill.slug}`, order: 0 };
}

export const needsMe = (skill: SkillSummary) => !!skill.draft?.mine && !!skill.draft.reviewed_by && skill.draft.stage !== "in_review";
