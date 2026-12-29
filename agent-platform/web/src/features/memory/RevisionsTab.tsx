"use client";

import { DataTable, errorText, RowActions, usePaging } from "@atlas/ui";
import { App, Button, Tag } from "antd";

import { t } from "@/i18n";
import { REVISION_KIND_LABEL, SOURCE_LABEL, memoryApi, useMemoryMutation, useMemoryRevisions } from "@/api/memories";
import type { MemoryRevision } from "@/api/types";

import { toMinute } from "@/lib/time";

function numbers(list: number[]) {
  return list.length ? list.map((n) => `#${n}`).join(" ") : "—";
}

export function RevisionsTab({ onOpenEntry }: { onOpenEntry: (n: number) => void }) {
  const { message, modal } = App.useApp();
  const { page, pagination } = usePaging("revisions");
  const revisionsQ = useMemoryRevisions(page);
  const undo = useMemoryMutation(memoryApi.undo);

  const confirmUndo = (r: MemoryRevision) =>
    modal.confirm({
      title: t("memory.confirmRevoke"),
      content: t("memory.revokeNote"),
      okText: t("common.undo"),
      onOk: () =>
        undo.mutateAsync(r.id).then(
          () => message.success(t("memory.revoked")),
          (e: Error) => message.error(errorText(e)),
        ),
    });

  return (
    <DataTable<MemoryRevision>
      rowKey="id"
      loading={revisionsQ.isPending}
      error={revisionsQ.error}
      onRetry={() => void revisionsQ.refetch()}
      dataSource={revisionsQ.data?.data ?? []}
      empty={t("memory.noRevisions")}
      pagination={pagination(revisionsQ.data?.total)}
      columns={[
        { title: t("common.time"), width: 150, render: (_, r) => toMinute(r.created_at) },
        {
          title: t("common.actions"),
          width: 90,
          render: (_, r) => (
            <span>
              {REVISION_KIND_LABEL[r.kind]}
              {r.undone_by && (
                <Tag style={{ marginLeft: 6 }} color="default">
                  {t("common.undone")}
                </Tag>
              )}
            </span>
          ),
        },
        { title: t("memory.topic"), width: 140, render: (_, r) => r.topic ?? "—" },
        {
          title: t("common.delete"),
          render: (_, r) =>
            r.removed.length ? (
              <span>
                {r.removed.map((n) => (
                  <Button key={n} type="link" size="small" style={{ padding: "0 2px" }} onClick={() => onOpenEntry(n)}>
                    #{n}
                  </Button>
                ))}
              </span>
            ) : (
              numbers(r.removed)
            ),
        },
        {
          title: t("memory.addedOrRestored"),
          render: (_, r) =>
            r.added.length ? (
              <span>
                {r.added.map((n) => (
                  <Button key={n} type="link" size="small" style={{ padding: "0 2px" }} onClick={() => onOpenEntry(n)}>
                    #{n}
                  </Button>
                ))}
              </span>
            ) : (
              numbers(r.added)
            ),
        },
        {
          title: t("common.source"),
          width: 110,
          render: (_, r) => (r.source ? SOURCE_LABEL[r.source] : "—"),
        },
        {
          title: t("common.actions"),
          width: 80,
          render: (_, r) => (
            <RowActions
              items={[r.kind === "write" && !r.undone_by && { key: "undo", label: t("common.undo"), primary: true, onClick: () => confirmUndo(r) }]}
            />
          ),
        },
      ]}
    />
  );
}
