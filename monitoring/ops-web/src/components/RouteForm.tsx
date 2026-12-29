"use client";

import { Form, Input, Select } from "antd";

import { t } from "@/i18n";
import { type Problem, useChannels } from "@/lib/monitoring";

import styles from "./edit.module.css";
import { type Draft, problemAt, put } from "./form";
import { Remove, Wrong } from "./MetricForm";
import { LEVEL } from "./tags";

const LEVELS = (["critical", "warning"] as const).map((v) => ({ value: v, label: LEVEL[v] }));
const REPEAT = [
  { value: "hourly", label: t("query.hourly") },
  { value: "daily", label: t("route.daily") },
  { value: "once", label: t("route.noRepeat") },
] as const;
const HOURS = [
  { value: "any", label: t("route.allDay") },
  { value: "day", label: t("route.daytime") },
] as const;

export function RouteForm({ draft: d, change, problems }: { draft: Draft; change: (part: Partial<Draft>) => void; problems: Problem[] }) {
  const channels = useChannels();
  const rules = d.rules.map((r) => ({ value: r.id, label: r.name || t("route.unnamedCondition") }));
  const dimensions = [{ value: "", label: t("common.unlimited") }, ...d.dimensions.filter((x) => x.column).map((x) => ({ value: x.column, label: x.name || x.column }))];
  const fixed = channels.data?.data.find((c) => c.fixed);
  if (!d.routes.length) return <div className="ops-muted">{t("route.fallback", { name: fixed ? t("route.quoted", { name: fixed.name }) : t("rule.defaultChannel") })}</div>;
  return (
    <div className={styles.stack}>
      {d.routes.map((r, i) => {
        const set = (part?: Partial<typeof r>) => change({ routes: put(d.routes, i, part) });
        return (
          <div key={i} className={styles.card}>
            <div className={styles.route}>
              <Form.Item label={t("channel.title")} required>
                <Select
                  aria-label={t("channel.title")}
                  value={r.channel_uuid}
                  loading={channels.isLoading}
                  options={channels.data?.data.map((c) => ({ value: c.channel_uuid, label: c.name }))}
                  placeholder={t("route.chooseChannel")}
                  onChange={(v) => set({ channel_uuid: v })}
                />
              </Form.Item>
              <Form.Item label={t("rule.severity")}>
                <Select aria-label={t("rule.severity")} value={r.level} options={LEVELS} onChange={(v) => set({ level: v })} />
              </Form.Item>
              <Form.Item label={t("route.repeat")} tooltip={t("route.repeatNote")}>
                <Select aria-label={t("route.repeat")} value={r.repeat} options={[...REPEAT]} onChange={(v) => set({ repeat: v })} />
              </Form.Item>
              <Form.Item label={t("route.period")} tooltip={t("route.daytimeNote")}>
                <Select aria-label={t("route.period")} value={r.hours} options={[...HOURS]} onChange={(v) => set({ hours: v })} />
              </Form.Item>
              <Remove label={t("route.remove")} onClick={() => set()} />
            </div>
            <div className={styles.match}>
              <Form.Item label={t("route.appliesTo")} className={styles.last}>
                <Select mode="multiple" aria-label={t("route.appliesTo")} value={r.rules} options={rules} placeholder={t("route.allConditions")} onChange={(v) => set({ rules: v })} />
              </Form.Item>
              <Form.Item label={t("route.matchField")} className={styles.last}>
                <Select aria-label={t("route.matchField")} value={r.dimension} options={dimensions} onChange={(v) => set({ dimension: v, equals: "" })} />
              </Form.Item>
              {r.dimension && (
                <Form.Item label={t("route.matchValues")} required className={styles.last}>
                  <Input aria-label={t("route.matchValues")} value={r.equals} onChange={(e) => set({ equals: e.target.value })} />
                </Form.Item>
              )}
            </div>
            <Wrong>{problemAt(problems, `routes.${i}`)}</Wrong>
          </div>
        );
      })}
    </div>
  );
}
