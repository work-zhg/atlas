"use client";

import { DataTable, ErrorBox } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Descriptions, Drawer, Skeleton, Tag } from "antd";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { useGates } from "@/lib/access";
import type { RootStatus } from "@/lib/types";

type Row = RootStatus["roots"][number];

function RootTag({ root: r }: { root: Row }) {
  if (r.missing) return <Tag color="error">{t("root.missing")}</Tag>;
  if (r.current) return <Tag color="success">{t("root.current")}</Tag>;
  return r.materials ? <Tag color="warning">{t("root.toReplace")}</Tag> : <Tag>{t("root.removable")}</Tag>;
}

export function RootDrawer({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const { owner } = useGates();
  const q = useQuery({ queryKey: ["root"], queryFn: () => api.get("/root") });
  const rewrap = useMutation({
    mutationFn: () => api.post("/root/rewrap", { to: q.data?.current }),
    retry: (times, error) => times < 8 && error instanceof ApiError && error.code === "ROOT_KEY_OUTDATED",
    retryDelay: 2000,
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["root"] });
      if (r.remaining) message.warning(t("root.rewrappedPartly", { rewrapped: r.rewrapped, remaining: r.remaining }));
      else message.success(t("root.rewrapped", { count: r.rewrapped }));
    },
  });
  const s = q.data;
  const waiting = s?.roots.filter((r) => !r.current && !r.missing).reduce((n, r) => n + r.materials, 0) ?? 0;

  return (
    <Drawer
      open
      width={640}
      title={t("root.title")}
      onClose={onClose}
      footer={
        <div className="ops-row" style={{ justifyContent: "flex-end" }}>
          <Button
            type="primary"
            loading={rewrap.isPending}
            disabled={owner.disabled || !waiting}
            title={owner.title}
            onClick={() => rewrap.mutate()}
          >
            {t("root.rewrap")}
          </Button>
        </div>
      }
    >
      <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      <ErrorBox error={rewrap.error} />
      {!s && !q.error && <Skeleton active />}
      {s && (
        <>
          {s.roots
            .filter((r) => r.missing && r.materials > 0)
            .map((r) => (
              <Alert key={r.id} type="error" showIcon style={{ marginBottom: 12 }} message={t("root.lost", { id: r.id, materials: r.materials })} />
            ))}
          {waiting > 0 && <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={t("root.waiting", { count: waiting })} />}
          <DataTable<Row>
            inset
            rowKey="id"
            dataSource={s.roots}
            empty={t("root.none")}
            columns={[
              { title: t("root.title"), minWidth: 120, render: (_, r) => <b className="ops-mono">{r.id}</b> },
              { title: t("common.status"), width: 120, render: (_, r) => <RootTag root={r} /> },
              { title: t("root.materials"), width: 140, align: "right", render: (_, r) => r.materials },
            ]}
          />
          <Descriptions
            column={1}
            style={{ marginTop: 20 }}
            items={[
              { key: "source", label: t("common.source"), children: <span className="ops-mono">{s.source}</span> },
              { key: "path", label: t("root.file"), children: <span className="ops-mono">{s.path}</span> },
            ]}
          />
        </>
      )}
    </Drawer>
  );
}
