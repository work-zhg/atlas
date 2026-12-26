"use client";

import { ErrorBox, errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Descriptions, Drawer, Skeleton, Space, Timeline } from "antd";
import Link from "next/link";
import { useState } from "react";

import { api } from "@/lib/api";
import { when } from "@/lib/format";
import { useRecord, type RecordRef } from "@/lib/hooks";

import { RecordStatus } from "./RecordStatus";

const PERSON = { queued: "等待发送", sending: "发送中", sent: "已发送", failed: "未送达", unknown: "结果未知" };

export function RecordDrawer({ at, onClose }: { at: RecordRef | null; onClose: () => void }) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const q = useRecord(at);
  const [busy, setBusy] = useState(false);
  const r = at ? q.data : undefined;

  const act = async (what: "resend" | "settle") => {
    if (!r) return;
    setBusy(true);
    try {
      await (what === "resend" ? api.post(`/records/out/${r.id}/resend`) : api.post(`/records/out/${r.id}/settle`));
      message.success(what === "resend" ? "已重新提交发送" : "已标记为已送达");
    } catch (e) {
      message.error(errorText(e));
    }
    setBusy(false);
    await Promise.all([qc.invalidateQueries({ queryKey: ["record"] }), qc.invalidateQueries({ queryKey: ["records"] })]);
  };
  const resend = () =>
    r?.status === "unknown"
      ? modal.confirm({
          title: "重新发送？",
          content: "上一次可能已经送达，重新发送后接收人可能收到两条。请先与接收人确认。",
          okText: "重新发送",
          onOk: () => act("resend"),
        })
      : void act("resend");

  return (
    <Drawer
      open={at !== null}
      width={480}
      title="消息详情"
      onClose={onClose}
      footer={
        r?.can_resend && (
          <Space style={{ display: "flex", justifyContent: "flex-end" }}>
            {(r.status === "unmatched" || r.status === "partial") && r.bot_name && (
              <Link href={`/matches?bot=${r.bot_id}&show=unmatched`}>查看账号匹配</Link>
            )}
            {r.status === "unknown" && (
              <Button disabled={busy} onClick={() => void act("settle")}>
                标记为已送达
              </Button>
            )}
            <Button type="primary" loading={busy} onClick={resend}>
              重新发送
            </Button>
          </Space>
        )
      }
    >
      {q.isLoadingError ? (
        <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      ) : !r ? (
        <Skeleton active />
      ) : (
        <>
          <Descriptions
            column={1}
            size="small"
            items={[
              { key: "status", label: "状态", children: <RecordStatus record={r} /> },
              { key: "direction", label: "方向", children: r.direction === "in" ? "接收" : "发送" },
              { key: "who", label: r.direction === "in" ? "发送人" : "接收人", children: r.people > 1 ? `${r.people} 人` : r.who },
              { key: "bot", label: "机器人", children: r.bot_name ?? "已删除的机器人" },
              { key: "system", label: "所属系统", children: r.system_name ?? "—" },
              { key: "channel", label: "渠道", children: r.channel_name ?? "—" },
              { key: "at", label: "时间", children: when(r.at) },
            ]}
          />
          <h3 className="ms-h3">处理过程</h3>
          <Timeline
            items={r.steps.map((s, n) => ({
              key: n,
              color: s.ok ? "blue" : "red",
              children: (
                <>
                  {s.text}
                  {s.note && <div className="ms-muted ms-xs">{s.note}</div>}
                  {s.at && <div className="ms-muted ms-xs">{when(s.at)}</div>}
                </>
              ),
            }))}
          />
          {r.recipients.length > 0 && (
            <>
              <h3 className="ms-h3">接收人</h3>
              <ul className="ms-people">
                {r.recipients.map((p, n) => (
                  <li key={n}>
                    <span>{p.name}</span>
                    <span className={p.status === "failed" ? "ms-bad" : "ms-muted"}>
                      {PERSON[p.status]}
                      {p.reason && `：${p.reason}`}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <h3 className="ms-h3">消息内容</h3>
          {r.private ? (
            <Alert type="info" showIcon message="聊天正文涉及用户隐私，管理员不可查看。" />
          ) : (
            <div className="ms-bubble">
              <b>{r.title}</b>
              <div className="ms-muted">{r.text ?? "正文已过保留期"}</div>
            </div>
          )}
        </>
      )}
    </Drawer>
  );
}
