"use client";

import { Alert, Button, Space } from "antd";
import Link from "next/link";

import { t } from "@/i18n";
import { memoryApi, useMemoryBackfills, useMemoryMutation } from "@/api/memories";

export function BackfillNotice({ linkToPage = false }: { linkToPage?: boolean }) {
  const { data } = useMemoryBackfills(true);
  const seen = useMemoryMutation((ids: string[]) => memoryApi.markBackfillsSeen(ids));
  const items = data?.data ?? [];
  if (!items.length) return null;

  const written = items.flatMap((b) => b.written);
  const splits = items.flatMap((b) => b.split);
  const ids = items.map((b) => b.id);
  const parts = [
    written.length ? t("memory.backfilled", { count: written.length }) : "",
    splits.length ? t("memory.splitTopics", { count: splits.length }) : "",
  ].filter(Boolean);

  return (
    <Alert
      type="info"
      showIcon
      style={{ marginBottom: 16 }}
      message={t("memory.afterChat", { actions: parts.join(t("memory.actionSeparator")) })}
      description={
        linkToPage ? undefined : (
          <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
            {written.slice(0, 8).map((w) => (
              <li key={`${String(w.revision)}-${String(w.number)}`}>
                {String(w.content)}
                <span style={{ color: "var(--fg-3)", marginLeft: 6 }}>
                  {String(w.topic)} #{String(w.number)}
                </span>
              </li>
            ))}
            {splits.map((s) => (
              <li key={`split-${String(s.topic)}`}>
                {t("memory.topicSplit", { topic: String(s.topic), parts: (s.into as string[]).join(t("common.listSeparator")) })}
              </li>
            ))}
          </ul>
        )
      }
      action={
        <Space direction={linkToPage ? "horizontal" : "vertical"}>
          {linkToPage && (
            <Link href="/memories">
              <Button size="small">{t("common.view")}</Button>
            </Link>
          )}
          <Button size="small" type="text" loading={seen.isPending} onClick={() => seen.mutate(ids)}>
            {t("memory.gotIt")}
          </Button>
        </Space>
      }
    />
  );
}
