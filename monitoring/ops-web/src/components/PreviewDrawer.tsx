"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, ErrorBox, LOCAL_PAGING } from "@atlas/ui";
import { clauses } from "@atlas/web-core";
import { Alert, Descriptions, Drawer, Skeleton, Tag } from "antd";

import { t } from "@/i18n";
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
    <Drawer open width={820} title={t("rule.tryRun")} onClose={onClose}>
      {busy ? <Skeleton active /> : <ErrorBox error={error} onRetry={onRetry} />}
      {!busy && result && <Result draft={draft} result={result} />}
    </Drawer>
  );
}

function Result({ draft, result }: { draft: Draft; result: Preview }) {
  const { data: channels } = useChannels();
  const firing = new Set(result.rules.flatMap((r) => r.firing));
  const channel = (id: string | null) => channels?.data.find((c) => (id ? c.channel_uuid === id : c.fixed))?.name ?? t("rule.defaultChannel");
  const past = result.rules.filter((r) => r.past_week !== null);
  return (
    <>
      {result.problems.length > 0 && <Alert type="warning" showIcon style={{ marginBottom: 16 }} message={clauses(result.problems.map((p) => p.message))} />}
      <Descriptions
        column={3}
        items={[
          { key: "rows", label: t("preview.rows"), children: result.total_rows },
          { key: "cost", label: t("common.duration"), children: t("preview.milliseconds", { value: result.elapsed_ms }) },
          { key: "firing", label: t("preview.fires"), children: firing.size },
          ...(result.data_at ? [{ key: "at", label: t("preview.dataTime"), children: dateTime(result.data_at) }] : []),
          ...(result.series > 0 ? [{ key: "series", label: t("preview.series"), children: `${result.series_of_others + result.series} / ${result.max_series}` }] : []),
        ]}
      />
      <div className="ops-subhead">{t("preview.result")}</div>
      <DataTable<Line>
        inset
        rowKey="at"
        dataSource={result.rows.map((cells, at) => ({ at, cells }))}
        pagination={LOCAL_PAGING}
        scroll={{ x: "max-content" }}
        empty={t("preview.empty")}
        columns={[
          ...result.columns.map((c) => ({ title: c.name, render: (_: unknown, r: Line) => String(r.cells[c.name] ?? "—") })),
          { title: t("common.result"), width: 90, render: (_: unknown, r: Line) => (firing.has(r.at) ? <Tag color="error">{t("preview.fires")}</Tag> : <Tag>{t("preview.notFiring")}</Tag>) },
        ]}
      />
      {result.total_rows > result.rows.length && <div className="ops-sub">{t("preview.firstRows", { count: result.rows.length })}</div>}
      {past.length > 0 && (
        <>
          <div className="ops-subhead">{t("preview.pastWeek")}</div>
          <Descriptions
            column={1}
            items={past.map((r) => ({ key: r.rule_id, label: draft.rules.find((x) => x.id === r.rule_id)?.name || r.text, children: t("preview.times", { count: r.past_week }) }))}
          />
        </>
      )}
      <div className="ops-subhead">{t("preview.notification")}</div>
      {result.routes.length === 0 && <div className="ops-muted">{t("preview.nothingToSend")}</div>}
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
