"use client";

import { usePathParams } from "@atlas/site";
import { Button, Card, Descriptions, Skeleton, Tabs, Tag } from "antd";
import { ErrorBox, PageHead, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { t } from "@/i18n";
import { CallersTab } from "@/components/key/CallersTab";
import { SampleDrawer } from "@/components/key/SampleDrawer";
import { VersionsTab } from "@/components/key/VersionsTab";
import { KeyForm } from "@/components/KeyForm";
import { useKeyActions } from "@/components/useKeyActions";
import { useGates } from "@/lib/access";
import { api } from "@/lib/api";
import { date } from "@/lib/format";

export default function KeyDetailPage() {
  const { id } = usePathParams("/keys/[id]");
  const { write, owner } = useGates();
  const actions = useKeyActions();
  const [panel, setPanel] = useState<"edit" | "sample" | null>(null);
  const q = useQuery({ queryKey: ["key", id], queryFn: () => api.get(`/keys/${id}`) });
  const k = q.data;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  if (!k) return <Skeleton active />;

  const enabled = k.status === "enabled";

  return (
    <>
      <PageHead
        back="/keys"
        title={k.code}
        tags={enabled ? <Tag color="success">{t("key.on")}</Tag> : <Tag>{t("key.off")}</Tag>}
        extra={
          <>
            <Button onClick={() => setPanel("sample")}>{t("key.sample")}</Button>
            {enabled ? (
              <Button type="primary" disabled={write.disabled} title={write.title} onClick={() => actions.rotate(k)}>
                {t("key.rotate")}
              </Button>
            ) : (
              <Button type="primary" disabled={owner.disabled} title={owner.title} onClick={() => void actions.enable(k)}>
                {t("common.enable")}
              </Button>
            )}
            <RowActions
              items={[
                { key: "edit", label: t("common.edit"), disabled: write.disabled, hint: write.title, onClick: () => setPanel("edit") },
                enabled && { key: "disable", label: t("common.disable"), danger: true, disabled: owner.disabled, hint: owner.title, onClick: () => actions.disable(k) },
              ]}
            />
          </>
        }
      />
      <Tabs
        items={[
          { key: "versions", label: t("key.versions"), children: <VersionsTab k={k} actions={actions} /> },
          { key: "callers", label: t("key.callers"), children: <CallersTab k={k} /> },
          {
            key: "info",
            label: t("common.basicInfo"),
            children: (
              <Card>
                <Descriptions
                  column={2}
                  items={[
                    { key: "code", label: t("key.code"), children: <span className="ops-mono">{k.code}</span> },
                    { key: "purpose", label: t("key.purpose"), children: k.purpose || "—" },
                    { key: "primary", label: t("key.primary"), children: `v${k.primary_version}` },
                    { key: "rotation", label: t("key.autoRotate"), children: t("key.everyDays", { count: k.rotation_days }) },
                    { key: "next", label: t("key.nextRotation"), children: date(k.next_rotation) },
                    { key: "by", label: t("key.createdBy"), children: k.created_by ?? "—" },
                    { key: "at", label: t("key.createdOn"), children: date(k.created_at) },
                  ]}
                />
              </Card>
            ),
          },
        ]}
      />
      {panel === "edit" && <KeyForm initial={k} callers={[]} onClose={() => setPanel(null)} />}
      {panel === "sample" && <SampleDrawer k={k} onClose={() => setPanel(null)} />}
    </>
  );
}
