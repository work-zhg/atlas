"use client";

import { Form, Input, Select } from "antd";

import { type Problem, useChannels } from "@/lib/monitoring";

import styles from "./edit.module.css";
import { type Draft, problemAt, put } from "./form";
import { Remove, Wrong } from "./MetricForm";
import { LEVEL } from "./tags";

const LEVELS = (["critical", "warning"] as const).map((v) => ({ value: v, label: LEVEL[v] }));
const REPEAT = [
  { value: "hourly", label: "每小时" },
  { value: "daily", label: "每天" },
  { value: "once", label: "不重复" },
] as const;
const HOURS = [
  { value: "any", label: "全天" },
  { value: "day", label: "仅白天" },
] as const;

export function RouteForm({ draft: d, change, problems }: { draft: Draft; change: (part: Partial<Draft>) => void; problems: Problem[] }) {
  const channels = useChannels();
  const rules = d.rules.map((r) => ({ value: r.id, label: r.name || "未命名条件" }));
  const dimensions = [{ value: "", label: "不限" }, ...d.dimensions.filter((x) => x.column).map((x) => ({ value: x.column, label: x.name || x.column }))];
  const fixed = channels.data?.data.find((c) => c.fixed);
  if (!d.routes.length) return <div className="ops-muted">未设置接收对象，告警将发送到{fixed ? `「${fixed.name}」` : "默认渠道"}</div>;
  return (
    <div className={styles.stack}>
      {d.routes.map((r, i) => {
        const set = (part?: Partial<typeof r>) => change({ routes: put(d.routes, i, part) });
        return (
          <div key={i} className={styles.card}>
            <div className={styles.route}>
              <Form.Item label="通知渠道" required>
                <Select
                  aria-label="通知渠道"
                  value={r.channel_uuid}
                  loading={channels.isLoading}
                  options={channels.data?.data.map((c) => ({ value: c.channel_uuid, label: c.name }))}
                  placeholder="选择通知渠道"
                  onChange={(v) => set({ channel_uuid: v })}
                />
              </Form.Item>
              <Form.Item label="级别">
                <Select aria-label="级别" value={r.level} options={LEVELS} onChange={(v) => set({ level: v })} />
              </Form.Item>
              <Form.Item label="重复通知" tooltip="告警未恢复时再次通知的间隔">
                <Select aria-label="重复通知" value={r.repeat} options={[...REPEAT]} onChange={(v) => set({ repeat: v })} />
              </Form.Item>
              <Form.Item label="通知时段" tooltip="仅白天：夜间触发的告警在次日白天通知">
                <Select aria-label="通知时段" value={r.hours} options={[...HOURS]} onChange={(v) => set({ hours: v })} />
              </Form.Item>
              <Remove label="删除接收对象" onClick={() => set()} />
            </div>
            <div className={styles.match}>
              <Form.Item label="适用条件" className={styles.last}>
                <Select mode="multiple" aria-label="适用条件" value={r.rules} options={rules} placeholder="全部条件" onChange={(v) => set({ rules: v })} />
              </Form.Item>
              <Form.Item label="匹配字段" className={styles.last}>
                <Select aria-label="匹配字段" value={r.dimension} options={dimensions} onChange={(v) => set({ dimension: v, equals: "" })} />
              </Form.Item>
              {r.dimension && (
                <Form.Item label="匹配值" required className={styles.last}>
                  <Input aria-label="匹配值" value={r.equals} onChange={(e) => set({ equals: e.target.value })} />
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
