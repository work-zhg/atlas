"use client";

import { usePathParams } from "@atlas/site";
import { Button, Card, Descriptions, Skeleton, Tabs, Tag } from "antd";
import { ErrorBox, PageHead, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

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
        tags={enabled ? <Tag color="success">启用</Tag> : <Tag>停用</Tag>}
        extra={
          <>
            <Button onClick={() => setPanel("sample")}>接入示例</Button>
            {enabled ? (
              <Button type="primary" disabled={write.disabled} title={write.title} onClick={() => actions.rotate(k)}>
                轮换
              </Button>
            ) : (
              <Button type="primary" disabled={owner.disabled} title={owner.title} onClick={() => void actions.enable(k)}>
                启用
              </Button>
            )}
            <RowActions
              items={[
                { key: "edit", label: "编辑", disabled: write.disabled, hint: write.title, onClick: () => setPanel("edit") },
                enabled && { key: "disable", label: "停用", danger: true, disabled: owner.disabled, hint: owner.title, onClick: () => actions.disable(k) },
              ]}
            />
          </>
        }
      />
      <Tabs
        items={[
          { key: "versions", label: "版本", children: <VersionsTab k={k} actions={actions} /> },
          { key: "callers", label: "授权应用", children: <CallersTab k={k} /> },
          {
            key: "info",
            label: "基本信息",
            children: (
              <Card>
                <Descriptions
                  column={2}
                  items={[
                    { key: "code", label: "密钥编码", children: <span className="ops-mono">{k.code}</span> },
                    { key: "purpose", label: "用途", children: k.purpose || "—" },
                    { key: "primary", label: "主版本", children: `v${k.primary_version}` },
                    { key: "rotation", label: "自动轮换", children: `每 ${k.rotation_days} 天` },
                    { key: "next", label: "下次轮换", children: date(k.next_rotation) },
                    { key: "by", label: "创建人", children: k.created_by ?? "—" },
                    { key: "at", label: "创建日期", children: date(k.created_at) },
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
