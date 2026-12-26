"use client";

import {
  capacityOps,
  NO_WRITE,
  type Quota,
  QUOTA_LABEL,
  quotaFields,
  QuotaModal,
  quotaText,
  type SystemInfo,
  type Usage,
  useAccess,
  useSystems,
  withCapability,
} from "@atlas/ops-ui";
import { DataTable, ErrorBox, errorText, RowActions } from "@atlas/ui";
import { useQueries, useQueryClient } from "@tanstack/react-query";
import { App, Tag } from "antd";
import { useState } from "react";

interface Row {
  key: string;
  system: SystemInfo;
  field: keyof Quota;
  used: number;
  cap: number | null | undefined;
  isDefault: boolean;
  first: boolean;
  span: number;
}

export function QuotaTab({ tenantId, open }: { tenantId: string; open: boolean }) {
  const acc = useAccess();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const { data } = useSystems();
  const systems = withCapability(data, "capacity").filter((s) => acc.read(s.module));
  const all = useQueries({
    queries: systems.map((s) => ({ queryKey: ["usage", s.code, tenantId], queryFn: () => capacityOps(s.code).get(`/usage/${tenantId}`) })),
  });
  const [editing, setEditing] = useState<SystemInfo | null>(null);
  const quotaOf = (s: SystemInfo): Quota => all[systems.indexOf(s)]?.data?.quota ?? {};

  const rows: Row[] = systems.flatMap((system, i) => {
    const got = all[i]?.data;
    if (!got) return [];
    const quota: Quota = got.quota;
    const usage: Usage = got.usage;
    const fields = quotaFields(quota);
    return fields.map((field, n) => ({
      key: `${system.code}.${field}`,
      system,
      field,
      used: usage[field] ?? 0,
      cap: quota[field],
      isDefault: got.is_default,
      first: n === 0,
      span: fields.length,
    }));
  });

  async function save(system: SystemInfo, body: Quota & { use_default?: boolean }) {
    try {
      await capacityOps(system.code).put(`/quotas/${tenantId}`, body);
      await qc.invalidateQueries({ queryKey: ["usage", system.code, tenantId] });
      message.success(body.use_default ? "已恢复默认配额" : "已保存");
    } catch (e) {
      message.error(errorText(e));
      throw e;
    }
  }

  const merged = (r: Row) => ({ rowSpan: r.first ? r.span : 0 });

  return (
    <>
      {all.map((q, i) => q.isLoadingError && <ErrorBox key={systems[i]!.code} error={q.error} onRetry={() => void q.refetch()} />)}
      <DataTable<Row>
        rowKey="key"
        loading={all.some((q) => q.isLoading)}
        dataSource={rows}
        empty="暂无配额"
        columns={[
          { title: "系统", width: 160, onCell: merged, render: (_, r) => r.system.name },
          { title: "资源", minWidth: 140, render: (_, r) => QUOTA_LABEL[r.field] },
          { title: "已使用", width: 130, align: "right", render: (_, r) => quotaText(r.field, r.used) },
          { title: "上限", width: 130, align: "right", render: (_, r) => quotaText(r.field, r.cap) },
          { title: "配置方式", width: 110, onCell: merged, render: (_, r) => (r.isDefault ? <Tag>默认</Tag> : <Tag color="processing">自定义</Tag>) },
          {
            title: "操作",
            width: 170,
            onCell: merged,
            render: (_, r) => {
              const allowed = open && acc.write(r.system.module);
              const hint = allowed ? undefined : NO_WRITE;
              return (
                <RowActions
                  items={[
                    { key: "edit", label: "调整", primary: true, disabled: !allowed, hint, onClick: () => setEditing(r.system) },
                    !r.isDefault && {
                      key: "reset",
                      label: "恢复默认",
                      primary: true,
                      disabled: !allowed,
                      hint,
                      onClick: () => void save(r.system, { use_default: true }).catch(() => undefined),
                    },
                  ]}
                />
              );
            },
          },
        ]}
      />
      {editing && (
        <QuotaModal title={`调整配额：${editing.name}`} quota={quotaOf(editing)} onSave={(body) => save(editing, body)} onClose={() => setEditing(null)} />
      )}
    </>
  );
}
