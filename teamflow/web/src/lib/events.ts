import { t } from "@/i18n";
import { STAGE_INLINE } from "./format";
import type { ProcessEvent } from "./types";

export type EventKind = "start" | "talk" | "review" | "pass" | "reject";

export interface Milestone {
  text: string;
  kind: EventKind;
  review: boolean;
  follows?: boolean;
}

export function foldMilestones<T extends { m: Milestone; group: string }>(rows: T[]): T[] {
  const out: T[] = [];
  for (const row of rows) {
    const prev = out[out.length - 1];
    if (row.m.follows && prev && prev.group === row.group) {
      out[out.length - 1] = { ...prev, m: { ...prev.m, text: `${prev.m.text} → ${row.m.text}` } };
    } else {
      out.push(row);
    }
  }
  return out;
}

const quote = (v: unknown) => (v ? t("event.quote", { text: String(v) }) : "");

export function describe(
  ev: ProcessEvent,
  who: (id: string | null) => string,
  nodeName: (id: string | null | undefined) => string,
): Milestone | null {
  const d = ev.data as Record<string, unknown>;
  const actor = who(ev.actor);
  const stage = STAGE_INLINE[(d.stage as "admit" | "exit") ?? "exit"] ?? "";
  const m = (text: string, kind: EventKind, review = false, follows = false): Milestone => ({ text, kind, review, follows });
  switch (ev.type) {
    case "process.started":
      return m(t("event.started", { actor }), "start");
    case "node.started": {
      const round = Number(d.round ?? 1);
      if (ev.actor && round <= 1) return m(t("event.nodeStarted", { actor }), "start");
      return m(round > 1 ? t("event.roundStarted", { round }) : t("event.autoStarted"), "start", false, round > 1);
    }
    case "message.sent":
      return m(t("event.instructed", { actor, text: quote(d.text) }), "talk");
    case "space.uploaded":
      return m(t("event.uploaded", { actor, path: String(d.path ?? "") }), "talk");
    case "submission.created": {
      const paths = (d.paths as string[] | undefined) ?? [];
      return m(t("event.submitted", { actor, round: Number(d.round ?? 1), paths: paths.join(t("common.listSeparator")) }), "review", true);
    }
    case "vote.cast":
      return d.decision === "approve" ? m(t("event.approved", { actor, stage, comment: quote(d.comment) }), "pass", true) : null;
    case "review.rejected":
      if (d.return_to) return m(t("event.returnedTo", { actor, name: nodeName(String(d.return_to)), comment: quote(d.comment) }), "reject", true);
      return m(t("event.returned", { actor, comment: quote(d.comment) }), "reject", true);
    case "node.exited":
      return m(t("event.exited"), "pass", true, true);
    case "node.passed":
      return m(t("event.nodePassed"), "pass", true, true);
    case "node.returned":
      return m(t("event.returnedBy", { name: nodeName(String(d.by ?? "")), comment: quote(d.comment) }), "reject", true);
    case "node.taken_over":
      return m(t("event.takenOver", { actor }), "talk");
    case "node.handed_back":
      return m(t("event.handedBack", { actor, note: quote(d.note) }), "talk");
    case "process.completed":
      return m(t("flow.completed"), "pass");
    case "process.terminated":
      return m(t("event.terminated", { actor, reason: quote(d.reason) }), "reject");
    case "form.updated": {
      const changes = (d.changes as { label: string; before: string; after: string }[] | undefined) ?? [];
      const text = changes.map((c) => `${c.label} ${c.before} → ${c.after}`).join(t("common.clauseSeparator"));
      return m(t("event.formUpdated", { actor, mark: d.by_agent ? t("event.byAgent") : "", text }), "talk");
    }
    default:
      return null;
  }
}
