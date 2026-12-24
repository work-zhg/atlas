"use client";

import { DataTable, ErrorBox } from "@atlas/ui";
import { dateTime } from "@atlas/ops-ui";
import { Tag } from "antd";

import { useChannels, type Preview } from "@/lib/monitoring";

import styles from "./edit.module.css";

/** 查出来的一行，和它是第几行 */
interface Line {
  at: number;
  cells: Preview["rows"][number];
}

/** 试运行的结果：查出来什么、哪几行超了、对方会收到什么 */
export function PreviewPanel({ result, error, onRetry }: { result: Preview | null; error: unknown; onRetry: () => void }) {
  const { data: channels } = useChannels();
  if (error) return <ErrorBox error={error} onRetry={onRetry} />;
  if (!result) return <div className="ops-muted">点「试运行」：真的查一次，看结果对不对、现在会触发哪些、对方会收到什么。不会发通知。</div>;
  const firing = new Set(result.rules.flatMap((r) => r.firing));
  const names = new Map(channels?.data.map((c) => [c.channel_uuid, c.name]));
  return (
    <div className={styles.form}>
      <div>
        <div className={styles.label}>
          查询结果{" "}
          <span className="ops-sub">
            {result.total_rows} 行，用了 {result.elapsed_ms} 毫秒{result.data_at && `，数据到 ${dateTime(result.data_at)}`}
          </span>
        </div>
        <DataTable<Line>
          inset
          rowKey="at"
          dataSource={result.rows.map((cells, at) => ({ at, cells }))}
          scroll={{ x: "max-content", y: 280 }}
          empty="没有查到数。条件按「没有超」算"
          columns={[
            { title: "", width: 70, render: (_: unknown, r: Line) => firing.has(r.at) && <Tag color="error">超了</Tag> },
            ...result.columns.map((c) => ({ title: c.name, render: (_: unknown, r: Line) => String(r.cells[c.name] ?? "—") })),
          ]}
        />
        {result.total_rows > result.rows.length && <div className="ops-sub">只显示前 {result.rows.length} 行</div>}
        {result.series > 0 && (
          <div className="ops-sub">
            占 {result.series} 条时间序列，全部加起来最多 {result.max_series} 条
          </div>
        )}
      </div>
      <div>
        <div className={styles.label}>
          对方会收到 <span className="ops-sub">现在就触发的话</span>
        </div>
        {result.routes.length === 0 && <div className="ops-muted">现在没有超的，不会发消息</div>}
        {result.routes.map((r) => (
          <div key={`${r.channel_uuid}:${r.level}`} className={styles.message}>
            <div className="ops-sub">发给 {r.channel_uuid ? (names.get(r.channel_uuid) ?? "已删除的渠道") : "运维群"}</div>
            <b>{r.title}</b>
            <div>{r.body}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
