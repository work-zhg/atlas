"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, RowActions } from "@atlas/ui";
import { Button, Descriptions, Drawer } from "antd";
import { useRouter } from "next/navigation";

import { monitoring, useCan } from "@/lib/api";
import { type Alert, useAct } from "@/lib/monitoring";

import { AlertTag, KIND, lasted, logsUrl } from "./alert";
import { LevelTag, MessageState } from "./tags";

type Told = Alert["told"][number];

export function AlertDrawer({ alert: a, onSilence, onClose }: { alert: Alert; onSilence: () => void; onClose: () => void }) {
  const can = useCan();
  const act = useAct();
  const router = useRouter();
  const logs = logsUrl(a);
  return (
    <Drawer
      open
      width={680}
      title={a.name}
      onClose={onClose}
      footer={
        <div className="ops-row" style={{ justifyContent: "flex-end" }}>
          {a.config_uuid && <Button onClick={() => router.push(`/configs/edit?id=${a.config_uuid}`)}>查看规则</Button>}
          {logs && <Button href={logs}>查看日志</Button>}
          {!a.ended_at && !a.silence && (
            <Button type="primary" disabled={!can.write} title={can.hint} onClick={onSilence}>
              静默
            </Button>
          )}
        </div>
      }
    >
      <Descriptions
        column={1}
        items={[
          { key: "object", label: "对象", children: a.object },
          { key: "kind", label: "类型", children: KIND[a.kind] },
          { key: "status", label: "状态", children: <AlertTag alert={a} /> },
          ...(a.silence ? [{ key: "silence", label: "静默", children: `至 ${dateTime(a.silence.until)}，${a.silence.by}：${a.silence.reason}` }] : []),
          ...(a.values.length ? [{ key: "values", label: a.ended_at ? "恢复前的值" : "当前值", children: a.values.join("，") }] : []),
          { key: "condition", label: "触发条件", children: a.condition || a.summary || "—" },
          { key: "started", label: "触发时间", children: dateTime(a.started_at) },
          ...(a.ended_at ? [{ key: "ended", label: "恢复时间", children: dateTime(a.ended_at) }] : []),
          { key: "lasted", label: "持续时间", children: lasted(a) },
        ]}
      />
      {(a.kind === "business" || a.told.length > 0) && (
        <>
          <div className="ops-subhead">通知记录</div>
          <DataTable<Told>
            inset
            rowKey={(t) => `${t.channel}:${t.level}`}
            dataSource={a.told}
            empty="暂无通知记录"
            columns={[
              { title: "接收对象", dataIndex: "channel" },
              { title: "级别", width: 80, render: (_, t) => <LevelTag level={t.level} /> },
              { title: "结果", minWidth: 160, render: (_, t) => <MessageState status={t.status} error={t.error} /> },
              { title: "时间", width: 180, render: (_, t) => dateTime(t.at) },
              {
                title: "操作",
                width: 90,
                render: (_, t) =>
                  t.status === "failed" &&
                  t.message_uuid && (
                    <RowActions
                      items={[
                        {
                          key: "retry",
                          label: "重新发送",
                          primary: true,
                          disabled: !can.write,
                          hint: can.hint,
                          onClick: () => void act(() => monitoring.post(`/monitoring/messages/${t.message_uuid!}/retry`), "已提交发送"),
                        },
                      ]}
                    />
                  ),
              },
            ]}
          />
        </>
      )}
    </Drawer>
  );
}
