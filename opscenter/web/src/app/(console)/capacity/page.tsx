"use client";

/**
 * 份额与容量：总量 → 企业份额 → 每人上限（每人上限由企业管理员在份额内自己定，不在这里）。
 * 各系统各管自己的共用设施（Atlas：同时运行的对话、沙箱、工作空间存储；知识库：知识库文件），只有数字。
 * 份额可以多分：总量占满时所有企业按先来后到排队。
 */
import { DataTable, errorText, PAGE_SIZE, PageHead, RowActions, usePaging } from "@atlas/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, Space, Tooltip } from "antd";
import Link from "next/link";
import { useState } from "react";

import { ErrorBox, OBSERVER_TIP, QUOTA_LABEL, SystemIcon, quotaText } from "@/components/common";
import { Icon } from "@/components/Icon";
import { QuotaModal } from "@/components/quota";
import { sys } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAccess, useSystems, withCapability } from "@/lib/session";
import { useTenantsById } from "@/lib/tenants";
import type { CapacityTotal, Quota, Quotas, SystemInfo, TenantQuota } from "@/lib/types";

export default function CapacityPage() {
  const { data: systems } = useSystems();
  return (
    <>
      <PageHead title="份额与容量" sub="份额管的是每个企业最多能占多少共用资源（同时运行的对话、沙箱、存储）。没单独定的企业用默认份额；企业里每个人的上限由企业管理员在份额内自己定" />
      <Space direction="vertical" style={{ width: "100%" }} size={16}>
        {withCapability(systems, "capacity").map((s) => (
          <SystemCapacity key={s.code} system={s} />
        ))}
      </Space>
    </>
  );
}

function SystemCapacity({ system }: { system: SystemInfo }) {
  // 份额存在各系统里：改这个系统的份额，要这个系统的模块读写
  const acc = useAccess();
  const admin = acc.write(system.module);
  const qc = useQueryClient();
  const { message } = App.useApp();
  const ops = sys(system.code);
  const total = useQuery({ queryKey: ["capacity", system.code], queryFn: () => ops.get<CapacityTotal>("/capacity") });
  const { page, pagination } = usePaging();
  const quotas = useQuery({
    queryKey: ["quotas", system.code, page],
    queryFn: () => ops.get<Quotas>(`/quotas?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}`),
    placeholderData: keepPreviousData,
  });
  const [editing, setEditing] = useState<"default" | TenantQuota | null>(null);
  const fields = Object.keys(quotas.data?.default ?? {});
  const own = quotas.data?.tenants ?? [];
  const names = useTenantsById(own.map((r) => r.tenant_uuid));
  const tenantOf = (id: string) => names.data?.get(id);

  async function save(path: string, body: Record<string, unknown>, ok: string) {
    try {
      await ops.put(path, body);
      await qc.invalidateQueries({ queryKey: ["quotas", system.code] });
      await qc.invalidateQueries({ queryKey: ["usage", system.code] });
      message.success(ok);
    } catch (e) {
      message.error(errorText(e));
      throw e;
    }
  }

  const stats: [string, string][] = [
    ...(total.data?.runs_per_instance !== undefined ? ([["每个实例的并发槽位", String(total.data.runs_per_instance)]] as [string, string][]) : []),
    ...Object.entries(total.data?.usage ?? {}).map(([k, v]) => [`当前用量 · ${QUOTA_LABEL[k] ?? k}`, quotaText(k, v)] as [string, string]),
  ];

  return (
    <Card
      title={
        <div className="ops-row">
          <SystemIcon code={system.code} size={26} />
          {system.name}
        </div>
      }
    >
      <ErrorBox error={total.error ?? quotas.error} />
      <div className="ops-stats" style={{ gridTemplateColumns: `repeat(${Math.max(stats.length, 1)}, minmax(0, 1fr))`, marginTop: 0 }}>
        {stats.map(([k, v]) => (
          <div key={k} className="ops-stat">
            <div className="k">{k}</div>
            <div className="v">{v}</div>
          </div>
        ))}
      </div>
      <div className="ops-def-row">
        <b>默认份额</b>
        {fields.map((k) => (
          <span key={k} className="ops-chip">
            {QUOTA_LABEL[k] ?? k} <b>{quotaText(k, quotas.data?.default[k as keyof Quota])}</b>
          </span>
        ))}
        <span className="ops-grow" />
        <Tooltip title={admin ? undefined : OBSERVER_TIP}>
          <Button icon={<Icon name="pencil" size={14} />} disabled={!admin || !quotas.data} onClick={() => setEditing("default")}>
            改默认份额
          </Button>
        </Tooltip>
      </div>
      <div className="ops-subhead">单独定了份额的企业 {quotas.data?.total ?? 0}</div>
      <DataTable<TenantQuota>
        inset
        rowKey="tenant_uuid"
        pagination={pagination(quotas.data?.total)}
        loading={quotas.isLoading}
        dataSource={own}
        empty="没有企业单独定份额，都用默认份额"
        columns={[
          {
            title: "企业",
            render: (_, r) => {
              const t = tenantOf(r.tenant_uuid);
              return (
                <Link href={`/tenants/${r.tenant_uuid}`}>
                  {t ? t.name : r.tenant_uuid} {t && <span className="ops-sub ops-mono">{t.code}</span>}
                </Link>
              );
            },
          },
          ...fields.map((k) => ({
            title: QUOTA_LABEL[k] ?? k,
            render: (_: unknown, r: TenantQuota) => (
              <span className="ops-nw">
                {quotaText(k, r.usage[k as keyof TenantQuota["usage"]])} <span className="ops-muted">/ {quotaText(k, r[k as keyof Quota])}</span>
              </span>
            ),
          })),
          { title: "改的人 · 时间", render: (_, r) => <span className="ops-muted">{r.updated_by} · {dateTime(r.updated_at)}</span> },
          {
            title: "",
            align: "right",
            render: (_, r) => (
              <RowActions
                items={[
                  { key: "edit", label: "修改", primary: true, disabled: !admin, hint: admin ? undefined : OBSERVER_TIP, onClick: () => setEditing(r) },
                  {
                    key: "default",
                    label: "改回默认份额",
                    disabled: !admin,
                    hint: admin ? undefined : OBSERVER_TIP,
                    onClick: () => void save(`/quotas/${r.tenant_uuid}`, { use_default: true }, "已改回默认份额").catch(() => undefined),
                  },
                ]}
              />
            ),
          },
        ]}
      />
      {editing === "default" && quotas.data && (
        <QuotaModal
          title={`${system.name} · 默认份额`}
          quota={quotas.data.default}
          hint="留空 = 不限。改默认份额是改系统参数，有修订历史；单独定了份额的企业不受影响"
          onSave={(body) => save("/quotas/default", body, "默认份额已保存（没单独定份额的企业都跟着变）")}
          onClose={() => setEditing(null)}
        />
      )}
      {editing && editing !== "default" && (
        <QuotaModal
          title={`${system.name} · ${tenantOf(editing.tenant_uuid)?.name ?? "企业"}的份额`}
          quota={Object.fromEntries(fields.map((k) => [k, editing[k as keyof Quota] ?? null]))}
          hint="留空 = 不限；只对这个企业生效"
          onSave={(body) => save(`/quotas/${editing.tenant_uuid}`, body, "份额已保存")}
          onClose={() => setEditing(null)}
        />
      )}
    </Card>
  );
}
