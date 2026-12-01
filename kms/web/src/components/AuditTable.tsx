"use client";

/**
 * 审计记录表 + 点行看抽屉。审计页、密钥详情的「审计」页签都用它。
 * 不在任何密钥调用方里的编码标红；被拒、失败的行下面写原因。不记明文，也不记密文。
 */
import { Alert, Drawer, Table, Tag } from "antd";
import Link from "next/link";
import { useState } from "react";

import { ACTION_TEXT, OUTCOME, REASON_TEXT, dateTime } from "@/lib/format";
import type { AuditEvent } from "@/lib/types";

import { Avatar, Mono } from "./common";
import { Icon } from "./Icon";

export function AuditTable({
  rows,
  loading,
  listedCallers,
  compact,
  pagination,
}: {
  rows: AuditEvent[];
  loading?: boolean;
  /** 各密钥上写着的调用方：不在里面的标红 */
  listedCallers: Set<string>;
  /** 密钥详情里用：不显示「密钥」列 */
  compact?: boolean;
  pagination?: { current: number; pageSize: number; total: number; onChange: (p: number) => void };
}) {
  const [open, setOpen] = useState<AuditEvent | null>(null);
  return (
    <>
      <Table<AuditEvent>
        rowKey="id"
        size="middle"
        loading={loading}
        dataSource={rows}
        pagination={pagination ? { ...pagination, showSizeChanger: false, showTotal: (t) => `共 ${t} 条` } : false}
        onRow={(e) => ({ onClick: () => setOpen(e), className: "kms-row-click" })}
        locale={{ emptyText: "没有记录" }}
        columns={[
          { title: "时间", dataIndex: "at", width: 150, render: (v: string) => <span className="kms-mono kms-nw">{dateTime(v)}</span> },
          {
            title: "操作",
            dataIndex: "action",
            render: (a: string) => (
              <div className="kms-nw">
                {ACTION_TEXT[a] ?? a}
                <div className="kms-xs kms-muted kms-mono">{a}</div>
              </div>
            ),
          },
          ...(compact
            ? []
            : [
                {
                  title: "密钥",
                  key: "key",
                  render: (_: unknown, e: AuditEvent) => (
                    <span className="kms-nw">
                      <Mono>{e.key_code ?? "—"}</Mono>
                      {e.version ? <span className="kms-xs kms-muted"> v{e.version}</span> : null}
                    </span>
                  ),
                },
              ]),
          {
            title: "调用方 / 人",
            key: "who",
            render: (_: unknown, e: AuditEvent) => (
              <span className="kms-nw kms-row">
                {e.caller && (
                  <Tag className="kms-mono" color={listedCallers.has(e.caller) ? undefined : "error"} style={{ margin: 0 }}>
                    {e.caller}
                  </Tag>
                )}
                {e.actor_name && (
                  <>
                    <Avatar name={e.actor_name} size={20} />
                    <span className="kms-sm">{e.actor_name}</span>
                  </>
                )}
                {!e.caller && !e.actor_name && <span className="kms-sm kms-muted">定时任务</span>}
              </span>
            ),
          },
          {
            title: "租户",
            dataIndex: "tenant_id",
            render: (t: string | null) => <span className="kms-xs kms-mono kms-muted">{t ? `${t.slice(0, 8)}…` : "—"}</span>,
          },
          {
            title: "结果",
            key: "outcome",
            render: (_: unknown, e: AuditEvent) => (
              <div>
                <Tag color={OUTCOME[e.outcome]?.color}>{OUTCOME[e.outcome]?.text ?? e.outcome}</Tag>
                {e.reason && (
                  <div className="kms-xs kms-muted" style={{ marginTop: 2, maxWidth: 260 }}>
                    {REASON_TEXT[e.reason] ?? e.reason}
                  </div>
                )}
              </div>
            ),
          },
        ]}
      />
      <AuditDrawer event={open} listedCallers={listedCallers} onClose={() => setOpen(null)} />
    </>
  );
}

/** 没有 kms:audit 的人看到的是锁定说明，不是空表 */
export function AuditLocked() {
  return (
    <div className="kms-lock">
      <Icon name="lock" size={36} />
      <h2>看审计要操作码 kms:audit</h2>
      <p className="kms-sm">
        审计是跨所有密钥的一类事，不看「密钥」数据权限的级别。请管理员在用户中心给你授内置角色「密钥审计员」。
      </p>
    </div>
  );
}

function AuditDrawer({
  event: e,
  listedCallers,
  onClose,
}: {
  event: AuditEvent | null;
  listedCallers: Set<string>;
  onClose: () => void;
}) {
  return (
    <Drawer
      open={!!e}
      onClose={onClose}
      width={520}
      title={
        e && (
          <div>
            {ACTION_TEXT[e.action] ?? e.action} · {OUTCOME[e.outcome]?.text}
            <div className="kms-xs kms-muted" style={{ fontWeight: 400 }}>
              {dateTime(e.at)} · 请求号 {e.request_id ?? "—"}
            </div>
          </div>
        )
      }
    >
      {e && (
        <>
          <dl className="kms-kv">
            <dt>操作</dt>
            <dd>
              {ACTION_TEXT[e.action] ?? e.action} <Mono>{e.action}</Mono>
            </dd>
            <dt>密钥</dt>
            <dd>
              {e.key_id ? <Link href={`/keys/${e.key_id}`} className="kms-mono">{e.key_code}</Link> : <Mono>{e.key_code ?? "—"}</Mono>}
              {e.version ? ` v${e.version}` : ""}
            </dd>
            <dt>调用方</dt>
            <dd>
              {e.caller ? (
                <>
                  <Mono>{e.caller}</Mono>
                  {!listedCallers.has(e.caller) && (
                    <Tag color="error" style={{ marginLeft: 6 }}>
                      不在任何密钥的调用方里
                    </Tag>
                  )}
                </>
              ) : (
                "—"
              )}
            </dd>
            <dt>人</dt>
            <dd>{e.actor_name ?? "—"}</dd>
            <dt>租户</dt>
            <dd>
              <Mono>{e.tenant_id ?? "—"}</Mono> <span className="kms-xs kms-muted">请求头 X-Tenant-Id，有就记</span>
            </dd>
            <dt>结果</dt>
            <dd>
              <Tag color={OUTCOME[e.outcome]?.color}>{OUTCOME[e.outcome]?.text}</Tag>
              {e.reason && <Mono>{e.reason}</Mono>}
            </dd>
            {e.reason && (
              <>
                <dt>原因</dt>
                <dd>{REASON_TEXT[e.reason] ?? e.reason}</dd>
              </>
            )}
            <dt>处理副本</dt>
            <dd>
              <Mono>{e.instance ?? "—"}</Mono>
            </dd>
          </dl>
          {e.params && Object.keys(e.params).length > 0 && (
            <>
              <div className="kms-label" style={{ marginTop: 16 }}>
                参数摘要
              </div>
              <pre className="kms-code">{JSON.stringify(e.params, null, 2)}</pre>
            </>
          )}
          <div className="kms-xs kms-muted" style={{ marginTop: 8 }}>
            <Icon name="lock" size={12} /> 不记明文，也不记密文。
          </div>
          {e.outcome === "failed" && e.reason !== "root_key_missing" && (
            <Alert
              style={{ marginTop: 12 }}
              type="warning"
              showIcon
              message="解不开对外一律回 DECRYPT_FAILED，不告诉调用方是哪种原因；这里是内部记录。常见原因：有人改了库里的密文，或者存的时候被截断了。"
            />
          )}
        </>
      )}
    </Drawer>
  );
}
