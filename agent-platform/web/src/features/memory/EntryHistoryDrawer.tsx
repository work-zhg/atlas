"use client";

import { errorText } from "@atlas/ui";
import { Drawer, Empty, Skeleton, Tag, Timeline } from "antd";

import { t } from "@/i18n";
import { sourceLabel, useMemoryEntry } from "@/api/memories";
import type { MemoryEntry } from "@/api/types";

import { toMinute } from "@/lib/time";

function stateTag(e: MemoryEntry) {
  if (e.status === "active") return <Tag color="green">{t("memory.active")}</Tag>;
  if (e.superseded_by) return <Tag>{t("memory.replacedBy", { number: e.superseded_by })}</Tag>;
  return <Tag>{t("memory.forgotten")}</Tag>;
}

export function EntryHistoryDrawer({ number, onClose }: { number: number | null; onClose: () => void }) {
  const { data, isPending, error } = useMemoryEntry(number);
  return (
    <Drawer title={t("memory.historyOf", { number: number ?? "" })} open={number !== null} onClose={onClose} width={480}>
      {error && <Empty description={errorText(error)} />}
      {isPending && number !== null && <Skeleton active />}
      {data && (
        <Timeline
          items={data.chain.map((e) => ({
            color: e.status === "active" ? "green" : "gray",
            children: (
              <div style={{ opacity: e.status === "active" ? 1 : 0.75 }}>
                <div style={{ display: "flex", gap: 6, alignItems: "center", marginBottom: 4 }}>
                  <span style={{ fontFamily: "var(--mono)", color: "var(--fg-3)" }}>#{e.number}</span>
                  {stateTag(e)}
                  <Tag>{sourceLabel(e.source)}</Tag>
                </div>
                <div style={{ lineHeight: 1.6, fontWeight: e.number === number ? 600 : 400 }}>{e.content}</div>
                <div style={{ fontSize: 12, color: "var(--fg-3)", marginTop: 2 }}>
                  {t("memory.topicAndTime", { topic: e.topic ?? "—", time: toMinute(e.occurred_at) })}
                  {e.retired_at ? t("memory.deletedAt", { time: toMinute(e.retired_at) }) : ""}
                </div>
              </div>
            ),
          }))}
        />
      )}
    </Drawer>
  );
}
