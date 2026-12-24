"use client";

import { Input, Select } from "antd";

import { useChannels, type Problem } from "@/lib/monitoring";

import { newRoute, problemAt, put, type Draft } from "./form";
import { Add, Remove, Wrong } from "./MetricForm";
import { LEVEL } from "./tags";
import styles from "./edit.module.css";

const LEVELS = (["critical", "warning"] as const).map((v) => ({ value: v, label: LEVEL[v] }));
const REPEAT = [
  { value: "hourly", label: "没恢复每小时提醒" },
  { value: "daily", label: "没恢复每天提醒" },
  { value: "once", label: "只通知一次" },
] as const;
const HOURS = [
  { value: "any", label: "随时" },
  { value: "day", label: "只在白天" },
] as const;

/** 第三块：超了通知谁。对上几条发几条 */
export function RouteForm({ draft: d, change, problems }: { draft: Draft; change: (part: Partial<Draft>) => void; problems: Problem[] }) {
  const channels = useChannels();
  const rules = d.rules.map((r) => ({ value: r.id, label: r.name || "（没起名字）" }));
  const dimensions = [{ value: "", label: "不看维度" }, ...d.dimensions.filter((x) => x.column).map((x) => ({ value: x.column, label: x.name || x.column }))];
  return (
    <div className={styles.form}>
      {d.routes.map((r, i) => {
        const set = (part?: Partial<typeof r>) => change({ routes: put(d.routes, i, part) });
        return (
          <div key={i} className={styles.card}>
            <div className={styles.line}>
              <span className={styles.lead}>哪些</span>
              <Select mode="multiple" aria-label="哪几条规则" value={r.rules} options={rules} placeholder="全部规则" style={{ flex: 1, minWidth: 140 }} onChange={(v) => set({ rules: v })} />
              <Select aria-label="看哪个维度" value={r.dimension} options={dimensions} style={{ width: 130 }} onChange={(v) => set({ dimension: v, equals: "" })} />
              {r.dimension && (
                <>
                  =
                  <Input aria-label="维度等于什么" value={r.equals} placeholder="完全一样才算" style={{ width: 150 }} onChange={(e) => set({ equals: e.target.value })} />
                </>
              )}
              <Remove label="删除这条路由" onClick={() => set()} />
            </div>
            <div className={styles.line}>
              <span className={styles.lead}>发给</span>
              <Select
                aria-label="通知渠道"
                value={r.channel_uuid}
                loading={channels.isLoading}
                options={channels.data?.data.map((c) => ({ value: c.channel_uuid, label: c.name }))}
                placeholder="选渠道"
                style={{ flex: 1, minWidth: 110 }}
                onChange={(v) => set({ channel_uuid: v })}
              />
              <Select aria-label="级别" value={r.level} options={LEVELS} style={{ width: 90 }} onChange={(v) => set({ level: v })} />
              <Select aria-label="多久再提醒" value={r.repeat} options={[...REPEAT]} style={{ width: 170 }} onChange={(v) => set({ repeat: v })} />
              <Select aria-label="什么时候通知" value={r.hours} options={[...HOURS]} style={{ width: 110 }} onChange={(v) => set({ hours: v })} />
            </div>
            {r.level === "critical" && r.hours === "day" && <div className="ops-sub">夜里触发的，要到第二天白天才通知</div>}
            <Wrong>{problemAt(problems, `routes.${i}`)}</Wrong>
          </div>
        );
      })}
      <div>
        <Add onClick={() => change({ routes: [...d.routes, newRoute()] })}>加路由</Add>
      </div>
      <div className="ops-sub">对上几条就发几条。一条都没对上的，发到运维群（警告，每天一次，只在白天）。</div>
    </div>
  );
}
