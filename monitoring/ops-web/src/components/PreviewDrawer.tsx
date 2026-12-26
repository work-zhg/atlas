"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, ErrorBox, LOCAL_PAGING } from "@atlas/ui";
import { Alert, Descriptions, Drawer, Skeleton, Tag } from "antd";

import { type Preview, useChannels } from "@/lib/monitoring";

import styles from "./edit.module.css";
import type { Draft } from "./form";
import { LevelTag } from "./tags";

interface Line {
  at: number;
  cells: Preview["rows"][number];
}

export function PreviewDrawer({
  draft,
  busy,
  result,
  error,
  onRetry,
  onClose,
}: {
  draft: Draft;
  busy: boolean;
  result: Preview | null;
  error: unknown;
  onRetry: () => void;
  onClose: () => void;
}) {
  return (
    <Drawer open width={820} title="试运行" onClose={onClose}>
      {busy ? <Skeleton active /> : <ErrorBox error={error} onRetry={onRetry} />}
      {!busy && result && <Result draft={draft} result={result} />}
    </Drawer>
  );
}

function Result({ draft, result }: { draft: Draft; result: Preview }) {
  const { data: channels } = useChannels();
  const firing = new Set(result.rules.flatMap((r) => r.firing));
  const channel = (id: string | null) => channels?.data.find((c) => (id ? c.channel_uuid === id : c.fixed))?.name ?? "默认渠道";
  const past = result.rules.filter((r) => r.past_week !== null);
  return (
    <>
      {result.problems.length > 0 && <Alert type="warning" showIcon style={{ marginBottom: 16 }} message={result.problems.map((p) => p.message).join("；")} />}
      <Descriptions
        column={3}
        items={[
          { key: "rows", label: "行数", children: result.total_rows },
          { key: "cost", label: "耗时", children: `${result.elapsed_ms} 毫秒` },
          { key: "firing", label: "触发", children: firing.size },
          ...(result.data_at ? [{ key: "at", label: "数据时间", children: dateTime(result.data_at) }] : []),
          ...(result.series > 0 ? [{ key: "series", label: "时间序列", children: `${result.series_of_others + result.series} / ${result.max_series}` }] : []),
        ]}
      />
      <div className="ops-subhead">查询结果</div>
      <DataTable<Line>
        inset
        rowKey="at"
        dataSource={result.rows.map((cells, at) => ({ at, cells }))}
        pagination={LOCAL_PAGING}
        scroll={{ x: "max-content" }}
        empty="查询无结果"
        columns={[
          ...result.columns.map((c) => ({ title: c.name, render: (_: unknown, r: Line) => String(r.cells[c.name] ?? "—") })),
          { title: "结果", width: 90, render: (_: unknown, r: Line) => (firing.has(r.at) ? <Tag color="error">触发</Tag> : <Tag>未触发</Tag>) },
        ]}
      />
      {result.total_rows > result.rows.length && <div className="ops-sub">仅显示前 {result.rows.length} 行</div>}
      {past.length > 0 && (
        <>
          <div className="ops-subhead">最近 7 天模拟触发次数</div>
          <Descriptions
            column={1}
            items={past.map((r) => ({ key: r.rule_id, label: draft.rules.find((x) => x.id === r.rule_id)?.name || r.text, children: `${r.past_week} 次` }))}
          />
        </>
      )}
      <div className="ops-subhead">通知预览</div>
      {result.routes.length === 0 && <div className="ops-muted">当前无触发，不发送通知</div>}
      {result.routes.map((r) => (
        <div key={`${r.channel_uuid}:${r.level}`} className={styles.message}>
          <div className="ops-row">
            {channel(r.channel_uuid)}
            <LevelTag level={r.level} />
          </div>
          <b>{r.title}</b>
          <div>{r.body}</div>
        </div>
      ))}
    </>
  );
}
