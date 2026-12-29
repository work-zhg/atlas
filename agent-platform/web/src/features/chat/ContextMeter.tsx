"use client";

import type { ContextUsageData } from "@atlas/chat-ui/src/lib/events";
import { errorText } from "@atlas/ui";
import {
  Alert,
  App,
  Button,
  Descriptions,
  Input,
  Modal,
  Progress,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { useCompactThread, useThreadContext } from "@/api/context";

const LABELS: Record<string, string> = {
  system: t("context.systemPrompt"),
  tools: t("context.toolDefinitions"),
  summary: t("context.earlySummary"),
  conversation: t("agent.chat"),
  tool_results: t("context.toolResults"),
  attachments: t("context.attachments"),
};

function color(pct: number, usage: ContextUsageData): string {
  const eff = usage.effective_window || usage.context_window;
  const t = usage.thresholds;
  if (t?.compact && usage.tokens >= t.compact) return "#cf1322";
  if (t?.clear && usage.tokens >= t.clear) return "#d48806";
  return pct >= 80 ? "#d48806" : eff ? "#1677ff" : "#1677ff";
}

function fmt(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(n >= 10_000 ? 0 : 1)}k` : String(n);
}

export function ContextMeter({
  threadId,
  live,
  running,
  minPercent = 0,
}: {
  threadId: string;
  live?: ContextUsageData;
  running: boolean;
  minPercent?: number;
}) {
  const { message } = App.useApp();
  const [open, setOpen] = useState(false);
  const [focus, setFocus] = useState("");
  const status = useThreadContext(threadId, !live);
  const compact = useCompactThread(threadId);
  const usage = live ?? status.data?.usage ?? undefined;
  if (!usage) return null;

  const eff = usage.effective_window || usage.context_window || 1;
  const pct = Math.min(100, Math.round((usage.tokens * 100) / eff));
  if (pct < minPercent && !open) return null;
  const comp = usage.composition;
  const total = comp ? Object.values(comp).reduce((a, b) => a + b, 0) : 0;

  async function doCompact() {
    try {
      const r = await compact.mutateAsync(focus);
      message.success(t("context.compacted", { count: r.messages_summarized }));
      setOpen(false);
      setFocus("");
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <>
      <Tooltip
        title={t("context.usedOf", { used: fmt(usage.tokens), limit: fmt(eff), basis: usage.basis === "usage" ? t("context.actualUsage") : usage.basis === "cli" ? t("context.reportedByCli") : t("context.estimated") })}
      >
        <button
          type="button"
          onClick={() => setOpen(true)}
          style={{
            display: "flex",
            alignItems: "center",
            gap: 6,
            background: "none",
            border: "none",
            cursor: "pointer",
            padding: "0 4px",
          }}
        >
          <Progress
            percent={pct}
            size={[80, 6]}
            showInfo={false}
            strokeColor={color(pct, usage)}
          />
          <span style={{ fontSize: 12, color: "var(--fg-3)" }}>{pct}%</span>
        </button>
      </Tooltip>
      <Modal
        title={t("context.title")}
        open={open}
        onCancel={() => setOpen(false)}
        footer={null}
        width={560}
        destroyOnHidden
      >
        <Descriptions
          size="small"
          column={1}
          bordered
          style={{ marginBottom: 12 }}
        >
          <Descriptions.Item label={t("context.used")}>
            {t("context.usedPercent", { used: fmt(usage.tokens), limit: fmt(eff), percent: pct })}
            {usage.basis !== "usage" && (
              <Tag style={{ marginLeft: 8 }}>
                {usage.basis === "cli" ? t("context.reportedByCli") : t("context.estimated")}
              </Tag>
            )}
          </Descriptions.Item>
          {usage.window_assumed && (
            <Descriptions.Item label={t("context.window")}>
              {fmt(usage.context_window)}
              <Tag color="warning" style={{ marginLeft: 8 }}>
                {t("context.estimate")}
              </Tag>
              <div style={{ fontSize: 12, color: "var(--fg-3)", marginTop: 4 }}>
                {t("context.windowUnknown")}
              </div>
            </Descriptions.Item>
          )}
          {usage.thresholds && (
            <Descriptions.Item label={t("context.thresholds")}>
              {t("context.compactAt", { clear: usage.thresholds.clear
                ? t("context.clearAt", { limit: fmt(usage.thresholds.clear) })
                : "", limit: fmt(usage.thresholds.compact) })}
              {usage.thresholds.warn
                ? t("context.warnAt", { limit: fmt(usage.thresholds.warn) })
                : ""}
            </Descriptions.Item>
          )}
          {status.data?.summary.present && (
            <Descriptions.Item label={t("context.summary")}>
              {t("context.summaryState", { times: status.data.summary.compact_count, chars: status.data.summary.chars })}
            </Descriptions.Item>
          )}
        </Descriptions>
        {comp && total > 0 && (
          <div style={{ marginBottom: 12 }}>
            <Typography.Text strong style={{ fontSize: 13 }}>
              {t("context.composition")}
            </Typography.Text>
            {Object.entries(comp)
              .filter(([, v]) => v > 0)
              .sort((a, b) => b[1] - a[1])
              .map(([k, v]) => (
                <div
                  key={k}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    fontSize: 12.5,
                    marginTop: 6,
                  }}
                >
                  <span style={{ width: 150 }}>{LABELS[k] ?? k}</span>
                  <Progress
                    percent={Math.round((v * 100) / total)}
                    size="small"
                    style={{ flex: 1, margin: 0 }}
                  />
                  <span
                    style={{
                      width: 52,
                      textAlign: "right",
                      color: "var(--fg-3)",
                    }}
                  >
                    {fmt(v)}
                  </span>
                </div>
              ))}
            {usage.attachments && usage.attachments.length > 0 && (
              <div style={{ fontSize: 12, color: "var(--fg-3)", marginTop: 6 }}>
                {t("context.turnAttachments", { items: usage.attachments.join(t("common.listSeparator")) })}
              </div>
            )}
          </div>
        )}
        {(usage.compaction_disabled || status.data?.compaction_disabled) && (
          <Alert
            type="warning"
            showIcon
            style={{ marginBottom: 12 }}
            message={t("context.compactPaused")}
          />
        )}
        {usage.basis === "cli" ? (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {t("context.managedByCli")}
          </Typography.Text>
        ) : (
          <>
            <Input.TextArea
              rows={2}
              placeholder={t("context.compactFocus")}
              value={focus}
              onChange={(e) => setFocus(e.target.value)}
              maxLength={2000}
            />
            <Button
              type="primary"
              style={{ marginTop: 8 }}
              loading={compact.isPending}
              disabled={running}
              onClick={doCompact}
            >
              {t("context.compactNow")}
            </Button>
            <Typography.Text
              type="secondary"
              style={{ fontSize: 12, marginLeft: 8 }}
            >
              {running
                ? t("context.compactAfterTurn")
                : t("context.compactHint")}
            </Typography.Text>
          </>
        )}
      </Modal>
    </>
  );
}
