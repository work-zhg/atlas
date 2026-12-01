"use client";

/** 密钥详情 · 用量：近 14 天每天解密次数；按调用方、按版本的近 24 小时。都从审计记录现算，不另存计数。 */
import { useQuery } from "@tanstack/react-query";
import { Card, Table } from "antd";

import { api } from "@/lib/api";
import { date, fmtN } from "@/lib/format";
import type { CallerStat, KeyDetail, UsageDay, VersionRow } from "@/lib/types";

import { ErrorBox, VersionTag } from "../common";

export function UsageTab({ k }: { k: KeyDetail }) {
  const usage = useQuery({
    queryKey: ["usage", k.id],
    queryFn: () => api.get<{ days: UsageDay[] }>(`/keys/${k.id}/usage`, { days: 14 }),
  });
  const days = usage.data?.days ?? [];
  const max = Math.max(1, ...days.map((d) => d.decrypt));
  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0,1.3fr) minmax(0,1fr)", gap: 16, alignItems: "start" }}>
      <Card size="small" title="近 14 天解密次数" extra={<span className="kms-xs kms-muted">从审计记录现算</span>}>
        <ErrorBox error={usage.error} />
        <div className="kms-bars">
          {days.map((d) => (
            <div className="b" key={d.date} title={`${d.date}：解密 ${d.decrypt}、加密 ${d.encrypt}、换新 ${d.rewrap}`}>
              <span>{d.decrypt ? fmtN(d.decrypt) : ""}</span>
              <i style={{ height: `${Math.round((d.decrypt / max) * 100)}%` }} />
            </div>
          ))}
        </div>
        <div className="kms-bars-x">
          {days.map((d, i) => (
            <span key={d.date}>{i % 2 ? "" : d.date.slice(5)}</span>
          ))}
        </div>
      </Card>
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <Card size="small" title="按调用方 · 近 24 小时">
          <Table<CallerStat>
            size="small"
            rowKey="caller"
            pagination={false}
            dataSource={k.caller_stats}
            locale={{ emptyText: "还没有调用方" }}
            columns={[
              { title: "调用方", dataIndex: "caller", render: (c: string) => <span className="kms-mono">{c}</span> },
              { title: "加密", render: (_, c) => fmtN(c.last24h.encrypt) },
              { title: "解密", render: (_, c) => fmtN(c.last24h.decrypt) },
              { title: "换新", render: (_, c) => fmtN(c.last24h.rewrap) },
              { title: "被拒", render: (_, c) => (c.last24h.denied ? <span style={{ color: "var(--danger)" }}>{c.last24h.denied}</span> : 0) },
            ]}
          />
          {k.denied_callers.map((u) => (
            <div key={u.caller} className="kms-sm" style={{ color: "var(--danger)", marginTop: 6 }}>
              <span className="kms-mono">{u.caller}</span>（不在调用方里）被拒 {u.count} 次
            </div>
          ))}
        </Card>
        <Card size="small" title="各版本最近一次解密">
          <Table<VersionRow>
            size="small"
            rowKey="version"
            pagination={false}
            showHeader={false}
            dataSource={k.versions}
            rowClassName={(v) => (v.state === "destroyed" ? "kms-dead" : "")}
            columns={[
              { dataIndex: "version", width: 60, render: (n: number) => <span className="kms-mono">v{n}</span> },
              { render: (_, v) => <VersionTag state={v.state} /> },
              { render: (_, v) => (v.state === "destroyed" ? "—" : v.last_read ? date(v.last_read) : <span className="kms-muted">还没有</span>) },
            ]}
          />
        </Card>
      </div>
    </div>
  );
}
