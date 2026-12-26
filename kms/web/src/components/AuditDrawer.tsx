"use client";

import { Descriptions, Drawer, Tag } from "antd";
import Link from "next/link";

import { ACTION_TEXT, dateTime, OUTCOME, REASON_TEXT } from "@/lib/format";
import type { AuditEvent } from "@/lib/types";

export function AuditDrawer({ event: e, onClose }: { event: AuditEvent; onClose: () => void }) {
  const outcome = OUTCOME[e.outcome];
  return (
    <Drawer open width={600} title={ACTION_TEXT[e.action] ?? e.action} onClose={onClose}>
      <Descriptions
        column={1}
        items={[
          { key: "outcome", label: "结果", children: <Tag color={outcome?.color}>{outcome?.text ?? e.outcome}</Tag> },
          ...(e.reason ? [{ key: "reason", label: "原因", children: REASON_TEXT[e.reason] ?? e.reason }] : []),
          { key: "key", label: "密钥", children: e.key_id ? <Link href={`/keys/${e.key_id}`}>{e.key_code}</Link> : (e.key_code ?? "—") },
          { key: "version", label: "版本", children: e.version ? `v${e.version}` : "—" },
          { key: "caller", label: "应用", children: e.caller ?? "—" },
          { key: "actor", label: "操作人", children: e.actor_name ?? "—" },
          { key: "tenant", label: "企业 ID", children: <span className="kms-mono">{e.tenant_id ?? "—"}</span> },
          { key: "request", label: "请求 ID", children: <span className="kms-mono">{e.request_id ?? "—"}</span> },
          { key: "at", label: "时间", children: dateTime(e.at) },
        ]}
      />
      {e.params && Object.keys(e.params).length > 0 && (
        <>
          <div className="kms-subhead">参数</div>
          <pre className="kms-code">{JSON.stringify(e.params, null, 2)}</pre>
        </>
      )}
    </Drawer>
  );
}
