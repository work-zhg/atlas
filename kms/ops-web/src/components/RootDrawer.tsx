"use client";

import { DataTable, ErrorBox } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Descriptions, Drawer, Skeleton, Tag } from "antd";

import { api } from "@/lib/api";
import { useGates } from "@/lib/access";
import type { RootStatus } from "@/lib/types";

type Row = RootStatus["roots"][number];

function RootTag({ root: r }: { root: Row }) {
  if (r.missing) return <Tag color="error">缺失</Tag>;
  if (r.current) return <Tag color="success">当前使用</Tag>;
  return r.materials ? <Tag color="warning">待更换</Tag> : <Tag>可移除</Tag>;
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
      if (r.remaining) message.warning(`已重新加密 ${r.rewrapped} 个密钥版本，剩余 ${r.remaining} 个，请再次执行`);
      else message.success(`已重新加密 ${r.rewrapped} 个密钥版本`);
    },
  });
  const s = q.data;
  const waiting = s?.roots.filter((r) => !r.current && !r.missing).reduce((n, r) => n + r.materials, 0) ?? 0;

  return (
    <Drawer
      open
      width={640}
      title="根密钥"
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
            使用当前根密钥重新加密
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
              <Alert key={r.id} type="error" showIcon style={{ marginBottom: 12 }} message={`根密钥 ${r.id} 缺失，${r.materials} 个密钥版本不能解密，请恢复根密钥文件后重启服务`} />
            ))}
          {waiting > 0 && <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={`${waiting} 个密钥版本仍由旧根密钥加密`} />}
          <DataTable<Row>
            inset
            rowKey="id"
            dataSource={s.roots}
            empty="暂无根密钥"
            columns={[
              { title: "根密钥", minWidth: 120, render: (_, r) => <b className="ops-mono">{r.id}</b> },
              { title: "状态", width: 120, render: (_, r) => <RootTag root={r} /> },
              { title: "加密的密钥版本", width: 140, align: "right", render: (_, r) => r.materials },
            ]}
          />
          <Descriptions
            column={1}
            style={{ marginTop: 20 }}
            items={[
              { key: "source", label: "来源", children: <span className="ops-mono">{s.source}</span> },
              { key: "path", label: "文件路径", children: <span className="ops-mono">{s.path}</span> },
            ]}
          />
        </>
      )}
    </Drawer>
  );
}
