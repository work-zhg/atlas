"use client";

/**
 * 密钥详情：头部（编码、状态、用途、谁建的）+ 四个数字 + 页签（版本、调用方、用量、审计、接入）。
 * 改动都走弹窗：不可恢复的（停用整把密钥、计划销毁）要输入编码确认，并写清后果。
 * 级别不够的按钮照样显示但置灰（悬停写要什么级别）；接口会再判一次。
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Dropdown, Input, Modal, Segmented, Tabs, Tag } from "antd";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { AuditLocked, AuditTable } from "@/components/AuditTable";
import { CallerChip, ConfirmInput, ErrorBox, Sq, TipButton } from "@/components/common";
import { Icon } from "@/components/Icon";
import { CallersTab } from "@/components/key/CallersTab";
import { IntegrateTab } from "@/components/key/IntegrateTab";
import { UsageTab } from "@/components/key/UsageTab";
import { VersionsTab, type VersionAction } from "@/components/key/VersionsTab";
import { api } from "@/lib/api";
import { date, daysSince, fmtN } from "@/lib/format";
import { atLeast, guard, levelOf, useMe } from "@/lib/session";
import type { AuditPage, KeyDetail, KeyList, VersionRow } from "@/lib/types";

type Dialog =
  | { kind: "rotate" }
  | { kind: "edit" }
  | { kind: "disableKey" }
  | { kind: "version"; action: VersionAction; v: VersionRow };

const TABS = ["versions", "callers", "usage", "audit", "integrate"] as const;
type Tab = (typeof TABS)[number];

export default function KeyDetailPage() {
  return (
    <Suspense>
      <KeyDetailView />
    </Suspense>
  );
}

function KeyDetailView() {
  const { id } = useParams<{ id: string }>();
  const search = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const { data: me } = useMe();
  const initial = search.get("tab") as Tab | null;
  const [tab, setTab] = useState<Tab>(initial && TABS.includes(initial) ? initial : "versions");
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [confirm, setConfirm] = useState("");
  const [days, setDays] = useState(30);
  const [purpose, setPurpose] = useState("");

  const q = useQuery({ queryKey: ["key", id], queryFn: () => api.get<KeyDetail>(`/keys/${id}`) });
  const k = q.data;
  const level = levelOf(me, id);

  const act = useMutation({
    mutationFn: async (d: Dialog): Promise<KeyDetail> => {
      if (d.kind === "rotate") return api.post(`/keys/${id}/rotate`);
      if (d.kind === "edit") return api.patch(`/keys/${id}`, { purpose: purpose.trim() });
      if (d.kind === "disableKey") return api.post(`/keys/${id}/disable`, { confirm });
      const base = `/keys/${id}/versions/${d.v.version}`;
      if (d.action === "disable") return api.post(`${base}/disable`);
      if (d.action === "enable") return api.post(`${base}/enable`);
      if (d.action === "destroy") return api.post(`${base}/schedule-destroy`, { days, confirm });
      return api.post(`${base}/cancel-destroy`);
    },
    onSuccess: (detail, d) => {
      qc.setQueryData(["key", id], detail);
      void qc.invalidateQueries({ queryKey: ["keys"] });
      void qc.invalidateQueries({ queryKey: ["key-audit", id] });
      setDialog(null);
      setConfirm("");
      message.success(
        d.kind === "rotate"
          ? `已轮换：v${detail.primary_version} 是主版本`
          : d.kind === "edit"
            ? "已保存"
            : d.kind === "disableKey"
              ? "这把密钥已停用"
              : "已改好",
      );
    },
  });

  const enableKey = useMutation({
    mutationFn: () => api.post<KeyDetail>(`/keys/${id}/enable`),
    onSuccess: (detail) => {
      qc.setQueryData(["key", id], detail);
      void qc.invalidateQueries({ queryKey: ["keys"] });
      message.success("这把密钥已恢复");
    },
  });

  if (q.error) return <ErrorBox error={q.error} />;
  if (!k) return null;
  const callers = Object.keys(k.callers);
  const open = (d: Dialog) => {
    act.reset();
    setConfirm("");
    setDays(30);
    setPurpose(k.purpose);
    setDialog(d);
  };
  const gWrite = guard(level, "WRITE");
  const live = k.versions.filter((v) => v.state !== "destroyed").length;

  return (
    <>
      <div className="kms-page-head" style={{ marginBottom: 6 }}>
        <Button type="text" aria-label="返回" icon={<Icon name="left" />} onClick={() => router.push("/keys")} />
        <Sq icon="key" size={40} />
        <div className="kms-grow">
          <div className="kms-row" style={{ flexWrap: "wrap" }}>
            <h1 className="kms-mono" style={{ fontSize: 19 }}>
              {k.code}
            </h1>
            {k.status === "enabled" ? <Tag color="success">启用</Tag> : <Tag color="error">已停用</Tag>}
          </div>
          <div className="kms-sm kms-muted" style={{ marginTop: 2 }}>
            {k.purpose || "（没写用途说明）"} · {k.created_by ? `${k.created_by} ` : ""}建于 {date(k.created_at)}
          </div>
        </div>
        <TipButton title={gWrite.disabled ? gWrite.title : undefined}>
          <Button icon={<Icon name="refresh" size={14} />} disabled={gWrite.disabled} onClick={() => open({ kind: "rotate" })}>
            立即轮换
          </Button>
        </TipButton>
        <Dropdown
          trigger={["click"]}
          menu={{
            items: [
              { key: "edit", icon: <Icon name="pencil" size={14} />, label: "改用途说明", disabled: !atLeast(level, "WRITE") },
              { type: "divider" },
              k.status === "enabled"
                ? {
                    key: "disable",
                    icon: <Icon name="ban" size={14} />,
                    label: atLeast(level, "OWNER") ? "停用整把密钥" : "停用整把密钥（要 Owner）",
                    danger: true,
                    disabled: !atLeast(level, "OWNER"),
                  }
                : {
                    key: "enable",
                    icon: <Icon name="power" size={14} />,
                    label: atLeast(level, "OWNER") ? "恢复这把密钥" : "恢复这把密钥（要 Owner）",
                    disabled: !atLeast(level, "OWNER"),
                  },
            ],
            onClick: ({ key }) => {
              if (key === "edit") open({ kind: "edit" });
              if (key === "disable") open({ kind: "disableKey" });
              if (key === "enable") enableKey.mutate();
            },
          }}
        >
          <Button aria-label="更多" icon={<Icon name="more" />} />
        </Dropdown>
      </div>
      {k.status !== "enabled" && (
        <Alert
          type="error"
          showIcon
          style={{ marginTop: 8 }}
          message="这把密钥已停用：所有版本的加密、解密、换新都被拒。用它的应用正在报错，恢复后马上可用。"
        />
      )}
      <ErrorBox error={enableKey.error} />
      <div className="kms-stats">
        <div className="kms-stat">
          <div className="k">主版本</div>
          <div className="v">
            v{k.primary_version} <span className="kms-xs kms-muted">{date(k.primary_created_at)} 起</span>
          </div>
        </div>
        <div className="kms-stat">
          <div className="k">下次自动轮换</div>
          <div className="v">
            {date(k.next_rotation)} <span className="kms-xs kms-muted">全平台每 {k.rotation_days} 天</span>
          </div>
        </div>
        <div className="kms-stat">
          <div className="k">调用方</div>
          <div className="v">{callers.length ? callers.map((c) => <CallerChip key={c} code={c} />) : <span className="kms-muted kms-sm">还没有</span>}</div>
        </div>
        <div className="kms-stat">
          <div className="k">近 24 小时</div>
          <div className="v">
            解密 {fmtN(k.last24h.decrypt)} · 加密 {fmtN(k.last24h.encrypt)}
            {k.last24h.denied > 0 && <Tag color="error" style={{ marginLeft: 6 }}>被拒 {k.last24h.denied}</Tag>}
            {k.last24h.failed > 0 && <Tag color="warning">解不开 {k.last24h.failed}</Tag>}
          </div>
        </div>
      </div>
      <Tabs
        activeKey={tab}
        onChange={(t) => setTab(t as Tab)}
        items={[
          { key: "versions", label: `版本 ${live}`, children: <VersionsTab k={k} level={level} onAction={(a, v) => open({ kind: "version", action: a, v })} /> },
          { key: "callers", label: `调用方 ${callers.length}`, children: <CallersTab k={k} level={level} canAudit={!!me?.can_audit} /> },
          { key: "usage", label: "用量", children: <UsageTab k={k} /> },
          { key: "audit", label: "审计", children: <KeyAudit k={k} canAudit={!!me?.can_audit} /> },
          { key: "integrate", label: "接入", children: <IntegrateTab k={k} /> },
        ]}
      />

      <KeyDialog
        k={k}
        dialog={dialog}
        confirm={confirm}
        setConfirm={setConfirm}
        days={days}
        setDays={setDays}
        destroyDays={me?.destroy_days ?? [7, 30]}
        purpose={purpose}
        setPurpose={setPurpose}
        pending={act.isPending}
        error={act.error}
        onOk={() => dialog && act.mutate(dialog)}
        onCancel={() => setDialog(null)}
      />
    </>
  );
}

/** 这把密钥的审计：没有 kms:audit 的人看到锁定说明，不是空表 */
function KeyAudit({ k, canAudit }: { k: KeyDetail; canAudit: boolean }) {
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["key-audit", k.id, page],
    queryFn: () => api.get<AuditPage>("/audit", { key_id: k.id, page, size: 20 }),
    enabled: canAudit,
  });
  const keys = useQuery({ queryKey: ["keys"], queryFn: () => api.get<KeyList>("/keys"), enabled: canAudit });
  if (!canAudit) return <AuditLocked />;
  return (
    <>
      <ErrorBox error={q.error} />
      <AuditTable
        rows={q.data?.items ?? []}
        loading={q.isLoading}
        compact
        listedCallers={new Set(keys.data?.callers ?? [])}
        pagination={{ current: page, pageSize: 20, total: q.data?.total ?? 0, onChange: setPage }}
      />
      <div className="kms-xs kms-muted" style={{ marginTop: 8 }}>
        只显示这把密钥最近 7 天的；<Link href={`/audit?key=${encodeURIComponent(k.code)}`}>到审计页按更多条件筛 →</Link>
      </div>
    </>
  );
}

function KeyDialog({
  k,
  dialog,
  confirm,
  setConfirm,
  days,
  setDays,
  destroyDays,
  purpose,
  setPurpose,
  pending,
  error,
  onOk,
  onCancel,
}: {
  k: KeyDetail;
  dialog: Dialog | null;
  confirm: string;
  setConfirm: (v: string) => void;
  days: number;
  setDays: (v: number) => void;
  destroyDays: [number, number];
  purpose: string;
  setPurpose: (v: string) => void;
  pending: boolean;
  error: unknown;
  onOk: () => void;
  onCancel: () => void;
}) {
  if (!dialog) return null;
  const typed = confirm.trim() === k.code;
  let title = "";
  let body: React.ReactNode = null;
  let ok = "确定";
  let danger = false;
  let disabled = false;

  if (dialog.kind === "rotate") {
    const n = k.primary_version;
    const rewrappers = Object.entries(k.callers)
      .filter(([, ops]) => ops.includes("rewrap"))
      .map(([c]) => c);
    title = `立即轮换 ${k.code}`;
    ok = "轮换";
    body = (
      <>
        <p>
          生成 <b>v{n + 1}</b> 当主版本，<b>v{n}</b> 变成可解密。
        </p>
        <ul className="kms-sm" style={{ paddingLeft: 18, color: "var(--fg-2)" }}>
          <li>新加密从这一刻起都用 v{n + 1}；v{n} 的旧密文照样能解，应用什么都不用做</li>
          <li>要把旧密文换成 v{n + 1}，由持有密文的应用跑换新（{rewrappers.join("、") || "还没有调用方勾了换新"}）</li>
          <li>下次自动轮换从 v{n + 1} 的生成时间重新算（全平台每 {k.rotation_days} 天）</li>
        </ul>
        <Alert type="info" showIcon message="怀疑材料泄露时才需要手动轮换；平时按周期自动轮换就够。" />
      </>
    );
  } else if (dialog.kind === "edit") {
    title = `改 ${k.code}`;
    ok = "保存";
    body = (
      <>
        <div className="kms-label">编码</div>
        <Input className="kms-mono" value={k.code} readOnly />
        <div className="kms-xs kms-muted" style={{ marginTop: 4 }}>
          建好不能改：应用代码和每条密文里都写着它。要改名就建新密钥，让应用把旧密文换新过去
        </div>
        <div className="kms-label" style={{ marginTop: 14 }}>
          用途说明
        </div>
        <Input value={purpose} maxLength={200} onChange={(e) => setPurpose(e.target.value)} />
      </>
    );
  } else if (dialog.kind === "disableKey") {
    title = `停用整把密钥 ${k.code}`;
    ok = "停用";
    danger = true;
    disabled = !typed;
    body = (
      <>
        <Alert
          type="error"
          showIcon
          message={`所有版本的加密、解密、换新马上都拒：${Object.keys(k.callers).join("、") || "调用方"} 用到这把密钥的功能会立刻报错（应用缓存里已解出来的最多还能用 5 分钟）。`}
        />
        <p className="kms-sm" style={{ marginTop: 10 }}>
          用于怀疑这个用途的机密被滥用时的应急。不删任何东西，恢复后马上可用。
        </p>
        <ConfirmInput code={k.code} value={confirm} onChange={setConfirm} />
      </>
    );
  } else {
    const v = dialog.v;
    if (dialog.action === "disable") {
      const recent = (daysSince(v.last_read) ?? 99) < 14;
      title = `停用 ${k.code} 的 v${v.version}`;
      ok = "停用";
      danger = recent;
      body = (
        <>
          <p>停用后，所有副本马上拒绝用 v{v.version} 的解密和换新，记审计。可以随时恢复。</p>
          {recent ? (
            <Alert
              type="error"
              showIcon
              message={`v${v.version} 最近一次解密是 ${date(v.last_read)}（${daysSince(v.last_read)} 天前），可能还有没换新的密文：停用后用到它们的请求会失败。`}
            />
          ) : (
            <Alert
              type="info"
              showIcon
              message={`v${v.version} ${v.last_read ? `最近一次解密是 ${date(v.last_read)}，` : "还没有解密过，"}停用两周后还没被拒过，就可以计划销毁。`}
            />
          )}
        </>
      );
    } else if (dialog.action === "enable") {
      title = `恢复 ${k.code} 的 v${v.version}`;
      ok = "恢复";
      body = <p>恢复成可解密：v{v.version} 的旧密文又能解了，换新也能用。</p>;
    } else if (dialog.action === "cancel") {
      title = `撤销销毁 ${k.code} 的 v${v.version}`;
      ok = "撤销销毁";
      body = <p>v{v.version} 回到「已停用」：仍然都拒，但不会被销毁。要用就再恢复。</p>;
    } else {
      const [lo, hi] = destroyDays;
      const choices = [lo, 14, hi].filter((d, i, a) => d >= lo && d <= hi && a.indexOf(d) === i);
      title = `计划销毁 ${k.code} 的 v${v.version}`;
      ok = "计划销毁";
      danger = true;
      disabled = !typed;
      body = (
        <>
          <Alert
            type="error"
            showIcon
            message={
              <>
                到期后删掉 v{v.version} 的材料：用 v{v.version} 加密、又没换新的数据<b>永远找不回来</b>。
              </>
            }
          />
          <div className="kms-label" style={{ marginTop: 14 }}>
            等多久再销毁
          </div>
          <Segmented value={days} onChange={(x) => setDays(Number(x))} options={choices.map((d) => ({ value: d, label: `${d} 天` }))} />
          <div className="kms-xs kms-muted" style={{ marginTop: 4 }}>
            等待期内 v{v.version} 的请求照样都拒，页面上能看到被拒了几次；发现问题可以撤销
          </div>
          <div className="kms-sm kms-muted" style={{ marginTop: 10 }}>
            停用于 {date(v.state_changed_at)}，之后被拒 {v.denied_since_disabled} 次。
          </div>
          <ConfirmInput code={k.code} value={confirm} onChange={setConfirm} />
        </>
      );
    }
  }

  return (
    <Modal
      open
      title={title}
      onCancel={onCancel}
      onOk={onOk}
      okText={ok}
      cancelText="取消"
      okButtonProps={{ danger, disabled, loading: pending }}
      destroyOnHidden
    >
      <ErrorBox error={error} />
      {body}
    </Modal>
  );
}
