"use client";

import { DataTable, errorText } from "@atlas/ui";
import { Alert, Empty, Spin, Tag, Tooltip, Typography } from "antd";

import { t } from "@/i18n";
import { relativeTime } from "@/lib/format";

import { type FunnelRow, type FunnelStatus, METHOD_LABEL, pathLabel, useRetrieval } from "./api";

const STAGE_LABEL: Record<string, string> = {
  semantic: t("funnel.semantic"),
  full_text: t("funnel.fullText"),
  identifier_recall: t("funnel.number"),
  merged: t("funnel.merge"),
  rerank: t("dataset.rerank"),
  threshold: t("dataset.scoreThreshold"),
  query_understanding: t("funnel.understanding"),
  diversity: t("funnel.diversity"),
  assemble: t("funnel.toSegments"),
  identifier_first: t("funnel.pinNumbers"),
  final: t("funnel.topK"),
  unavailable: t("funnel.modelSkipped"),
};

const STATUS: Record<FunnelStatus, { label: string; color: string; hint: string }> = {
  selected: { label: t("funnel.selected"), color: "green", hint: t("funnel.selectedHint") },
  truncated: { label: t("funnel.rankedLow"), color: "orange", hint: t("funnel.rankedLowHint") },
  below_threshold: { label: t("funnel.belowThreshold"), color: "red", hint: t("funnel.belowThresholdHint") },
  missing: { label: t("funnel.segmentDeleted"), color: "default", hint: t("funnel.segmentDeletedHint") },
  dropped: { label: t("funnel.dropped"), color: "default", hint: t("funnel.droppedHint") },
};

export function RetrievalFunnel({ id }: { id: string }) {
  const { data, isLoading, error } = useRetrieval(id);
  if (isLoading) return <Spin style={{ display: "block", marginTop: 40 }} />;
  if (error) return <Alert type="error" message={errorText(error)} />;
  if (!data) return null;

  const stages = data.stages;
  const outages = [
    ...stages
      .filter((st) => st.name === "unavailable")
      .map((st) => t("funnel.notSearched", { name: st.dataset_name ?? t("common.knowledgeBase"), reason: String(st.attrs.reason ?? "") })),
    ...stages.filter((st) => st.attrs.degraded).map((st) => t("funnel.noRerank", { reason: String(st.attrs.degraded) })),
  ];
  const columns = [
    {
      title: t("common.result"),
      key: "status",
      width: 96,
      fixed: "left" as const,
      render: (_: unknown, r: FunnelRow) => {
        const s = STATUS[r.status];
        const at = r.dropped_at != null ? stages[r.dropped_at] : null;
        return (
          <Tooltip title={at ? t("funnel.atStage", { hint: s.hint, name: STAGE_LABEL[at.name] ?? at.name }) : s.hint}>
            <Tag color={s.color}>{r.final_rank ? `#${r.final_rank} ${s.label}` : s.label}</Tag>
          </Tooltip>
        );
      },
    },
    {
      title: t("dataset.segment"),
      key: "segment",
      width: 300,
      render: (_: unknown, r: FunnelRow) =>
        r.deleted ? (
          <Typography.Text type="secondary">{t("funnel.deletedSegment", { id: r.segment_uuid.slice(0, 8) })}</Typography.Text>
        ) : (
          <div style={{ fontSize: 12 }}>
            <div style={{ color: "var(--fg-3)" }}>
              {data.datasets.length > 1 && `${r.dataset_name} · `}
              {t("dataset.segmentOf", { document: r.document_name, position: r.position })}
            </div>
            {r.title_path.length > 0 && (
              <Tag color="blue" style={{ margin: "2px 0" }}>
                {pathLabel(r.title_path)}
              </Tag>
            )}
            <Tooltip title={<div style={{ whiteSpace: "pre-wrap" }}>{r.content}</div>}>
              <div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 300 }}>
                {r.content}
              </div>
            </Tooltip>
          </div>
        ),
    },
    ...stages.map((st, i) => ({
      title: (
        <Tooltip title={stageHint(st.attrs)}>
          <div style={{ fontSize: 12, lineHeight: 1.4 }}>
            {STAGE_LABEL[st.name] ?? st.name}
            {data.datasets.length > 1 && st.dataset_name && (
              <div style={{ color: "var(--fg-3)" }}>{st.dataset_name}</div>
            )}
            <div style={{ color: "var(--fg-3)", fontWeight: "normal" }}>
              {t("funnel.stageCount", { count: st.count, ms: st.elapsed_ms !== null ? ` · ${Math.round(st.elapsed_ms)}ms` : "" })}
            </div>
          </div>
        </Tooltip>
      ),
      key: `s${i}`,
      width: 96,
      render: (_: unknown, r: FunnelRow) => {
        const c = r.cells[i];
        if (!c) return <span style={{ color: r.dropped_at === i ? "var(--danger, #cf1322)" : "var(--fg-4, #ccc)" }}>{r.dropped_at === i ? "✕" : "—"}</span>;
        return (
          <div style={{ fontSize: 12, lineHeight: 1.4 }}>
            <b>#{c.rank}</b> {c.score.toFixed(3)}
            {c.points > 1 && <div style={{ color: "var(--fg-3)" }}>{t("funnel.chunks", { count: c.points })}</div>}
          </div>
        );
      },
    })),
  ];

  return (
    <div>
      <div style={{ display: "flex", gap: 12, alignItems: "baseline", flexWrap: "wrap", marginBottom: 8 }}>
        <Typography.Text strong>{data.query}</Typography.Text>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {METHOD_LABEL[data.config.search_method]} · top_k {data.config.top_k}
          {data.config.score_threshold_enabled && t("funnel.threshold", { score: data.config.score_threshold })}
          {" · "}
          {data.latency_ms}ms · {data.source} · {relativeTime(data.created_at)}
        </Typography.Text>
        {data.trace_url ? (
          <a href={data.trace_url} target="_blank" rel="noreferrer" style={{ fontSize: 12 }}>
            {t("funnel.viewTrace")}
          </a>
        ) : (
          data.trace_id && (
            <Typography.Text type="secondary" copyable style={{ fontSize: 12 }}>
              {data.trace_id}
            </Typography.Text>
          )
        )}
      </div>
      {outages.length > 0 && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 8 }}
          message={outages.map((m) => (
            <div key={m}>{m}</div>
          ))}
        />
      )}
      {data.rows.length === 0 ? (
        <Empty description={t("funnel.noCandidates")} />
      ) : (
        <DataTable
          inset
          rowKey="segment_uuid"
          columns={columns}
          dataSource={data.rows}
          scroll={{ x: 400 + stages.length * 96 }}
        />
      )}
      <Typography.Paragraph type="secondary" style={{ fontSize: 12, marginTop: 8 }}>
        {t("funnel.note", { note: data.truncated ? t("funnel.truncatedNote") : "" })}
      </Typography.Paragraph>
    </div>
  );
}

function stageHint(attrs: Record<string, unknown>): string | undefined {
  const parts = Object.entries(attrs)
    .filter(([, v]) => v !== null && v !== undefined)
    .map(([k, v]) => `${k}: ${String(v)}`);
  return parts.length ? parts.join(t("memory.actionSeparator")) : undefined;
}
