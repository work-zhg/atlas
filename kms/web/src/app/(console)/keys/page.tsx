"use client";

/**
 * 密钥列表：指标（密钥数、调用方、近 24 小时解密、被拒 / 失败）、待销毁横幅、搜索、表格、新建抽屉。
 * 只列看得到的密钥（这把 ≥ 只读）；新建要「全部密钥」读写。
 */
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Input, Table, Tag } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { CallerChip, ErrorBox, PageHead, Sq, TipButton } from "@/components/common";
import { Icon } from "@/components/Icon";
import { NewKeyDrawer } from "@/components/NewKeyDrawer";
import { api } from "@/lib/api";
import { date, daysUntil, fmtN } from "@/lib/format";
import { guard, levelOf, useMe } from "@/lib/session";
import type { KeyList, KeySummary } from "@/lib/types";

export default function KeysPage() {
  const router = useRouter();
  const { data: me } = useMe();
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const list = useQuery({ queryKey: ["keys"], queryFn: () => api.get<KeyList>("/keys"), refetchInterval: 60_000 });
  const keys = list.data?.items ?? [];

  const shown = useMemo(() => {
    const k = q.trim().toLowerCase();
    if (!k) return keys;
    return keys.filter(
      (x) => x.code.includes(k) || x.purpose.toLowerCase().includes(k) || Object.keys(x.callers).some((c) => c.includes(k)),
    );
  }, [keys, q]);

  const decrypt = keys.reduce((n, k) => n + k.last24h.decrypt, 0);
  const bad = keys.reduce((n, k) => n + k.last24h.denied + k.last24h.failed, 0);
  const versions = keys.reduce((n, k) => n + k.live_versions, 0);
  const pending = keys.flatMap((k) => k.pending_destroy.map((p) => ({ k, ...p })));
  const g = guard(levelOf(me), "WRITE", "「全部密钥」");

  return (
    <>
      <PageHead
        title="密钥"
        sub="一个用途一把。应用按编码引用；每条密文开头也写着编码和版本，解密不用另传。调用方直接写在密钥上"
        extra={
          <TipButton title={g.disabled ? g.title : undefined}>
            <Button type="primary" icon={<Icon name="plus" size={14} />} disabled={g.disabled} onClick={() => setCreating(true)}>
              新建密钥
            </Button>
          </TipButton>
        }
      />
      <ErrorBox error={list.error} />
      <div className="kms-kpis">
        <div className="kms-kpi">
          <Sq icon="key" />
          <div>
            <div className="k">密钥</div>
            <div className="v">
              {keys.length}
              <span className="u"> 把</span>
            </div>
            <div className="kms-xs kms-muted">{versions} 个可用的版本</div>
          </div>
        </div>
        <div className="kms-kpi">
          <Sq icon="plug" color="#8b5cf6" />
          <div>
            <div className="k">调用方</div>
            <div className="v">
              {list.data?.callers.length ?? 0}
              <span className="u"> 个</span>
            </div>
            <div className="kms-xs kms-muted">写在各密钥上，按 X-Caller-App 认</div>
          </div>
        </div>
        <div className="kms-kpi">
          <Sq icon="unlock" color="#0ea5e9" />
          <div>
            <div className="k">近 24 小时解密</div>
            <div className="v">
              {fmtN(decrypt)}
              <span className="u"> 次</span>
            </div>
            <div className="kms-xs kms-muted">应用侧缓存 5 分钟后的次数</div>
          </div>
        </div>
        <div
          className="kms-kpi"
          data-click={me?.can_audit ? "1" : undefined}
          onClick={() => me?.can_audit && router.push("/audit?outcome=bad")}
        >
          <Sq icon="ban" color="#ef4444" />
          <div>
            <div className="k">近 24 小时被拒 / 失败</div>
            <div className="v" style={{ color: bad ? "var(--danger)" : undefined }}>
              {bad}
              <span className="u"> 次</span>
            </div>
            <div className="kms-xs kms-muted">{me?.can_audit ? "点开看审计" : "看审计要 kms:audit"}</div>
          </div>
        </div>
      </div>
      {pending.map(({ k, version, destroy_after }) => (
        <Alert
          key={`${k.id}-${version}`}
          type="warning"
          showIcon
          style={{ marginBottom: 8 }}
          message={
            <>
              <b>{k.code}</b> 的 v{version} 待销毁，{date(destroy_after)} 到期（还有 {daysUntil(destroy_after)} 天）。到期后用 v{version}
              加密、没换新的数据永远解不开。
              <Link href={`/keys/${k.id}`} style={{ marginLeft: 6 }}>
                去看看 →
              </Link>
            </>
          }
        />
      ))}
      <div className="kms-toolbar">
        <Input
          allowClear
          prefix={<Icon name="search" size={14} />}
          placeholder="搜编码、用途或调用方"
          style={{ width: 300 }}
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      <Table<KeySummary>
        rowKey="id"
        loading={list.isLoading}
        dataSource={shown}
        pagination={false}
        onRow={(k) => ({ onClick: () => router.push(`/keys/${k.id}`), className: "kms-row-click" })}
        locale={{ emptyText: keys.length ? "没有匹配的密钥" : "还没有密钥" }}
        columns={[
          {
            title: "密钥",
            render: (_, k) => (
              <div className="kms-row">
                <Sq icon="key" size={30} />
                <div>
                  <b className="kms-mono" style={{ fontSize: 13.5 }}>
                    {k.code}
                  </b>
                  <div className="kms-sm kms-muted">{k.purpose || "（没写用途说明）"}</div>
                </div>
              </div>
            ),
          },
          {
            title: "主版本",
            render: (_, k) => (
              <span className="kms-nw">
                <b>v{k.primary_version}</b> <span className="kms-xs kms-muted">· {date(k.primary_created_at)}</span>
              </span>
            ),
          },
          { title: "下次轮换", render: (_, k) => <span className="kms-nw">{date(k.next_rotation)}</span> },
          {
            title: "调用方",
            render: (_, k) =>
              Object.keys(k.callers).length ? (
                Object.keys(k.callers).map((c) => <CallerChip key={c} code={c} />)
              ) : (
                <span className="kms-muted kms-sm">还没有</span>
              ),
          },
          {
            title: "近 24 小时",
            render: (_, k) => (
              <div className="kms-sm kms-nw">
                {k.last24h.decrypt || k.last24h.encrypt ? (
                  `解密 ${fmtN(k.last24h.decrypt)} · 加密 ${fmtN(k.last24h.encrypt)}`
                ) : (
                  <span className="kms-muted">还没有调用</span>
                )}
                {k.last24h.denied > 0 && <div className="kms-xs" style={{ color: "var(--danger)" }}>被拒 {k.last24h.denied}</div>}
                {k.last24h.failed > 0 && <div className="kms-xs" style={{ color: "#b45309" }}>解不开 {k.last24h.failed}</div>}
              </div>
            ),
          },
          {
            title: "状态",
            render: (_, k) => (
              <span className="kms-nw">
                {k.status === "enabled" ? <Tag color="success">启用</Tag> : <Tag color="error">已停用</Tag>}
                {k.pending_destroy.length > 0 && <Tag color="error">有版本待销毁</Tag>}
              </span>
            ),
          },
        ]}
      />
      <NewKeyDrawer
        open={creating}
        onClose={() => setCreating(false)}
        existing={keys.map((k) => k.code)}
        rotationDays={list.data?.rotation_days ?? me?.rotation_days ?? 365}
      />
    </>
  );
}
