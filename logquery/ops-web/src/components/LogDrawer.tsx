"use client";

import { copyText } from "@atlas/ui";
import { App, Button, Descriptions, Drawer, Tag } from "antd";
import dayjs from "dayjs";

import { levelOf, type LogLine } from "@/lib/logs";

const LINKED: Record<string, string> = { request_id: "请求 ID", caused_by: "上游请求 ID" };

export function LogDrawer({ line, onRequest, onClose }: { line: LogLine; onRequest: (id: string) => void; onClose: () => void }) {
  const { message } = App.useApp();
  const level = levelOf(line.level);
  const request = line.fields.request_id ?? line.fields.caused_by;
  const copy = async () => {
    if (await copyText(JSON.stringify({ at: line.at, level: line.level, service: line.service, message: line.message, ...line.fields }, null, 2))) message.success("已复制");
  };
  return (
    <Drawer
      open
      width={760}
      title="日志详情"
      onClose={onClose}
      footer={
        <div className="ops-row" style={{ justifyContent: "flex-end" }}>
          <Button onClick={() => void copy()}>复制</Button>
          {request && (
            <Button type="primary" onClick={() => onRequest(request)}>
              查看同一请求
            </Button>
          )}
        </div>
      }
    >
      <Descriptions
        column={1}
        items={[
          { key: "at", label: "时间", children: dayjs(line.at).format("YYYY-MM-DD HH:mm:ss.SSS") },
          { key: "level", label: "级别", children: <Tag color={level.tag}>{level.label}</Tag> },
          { key: "service", label: "服务", children: line.service },
          ...Object.entries(line.fields).map(([name, value]) => ({ key: `f:${name}`, label: LINKED[name] ?? name, children: <span className="ops-mono">{value}</span> })),
        ]}
      />
      <div className="ops-subhead">内容</div>
      <pre className="ops-code" style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
        {line.message}
      </pre>
    </Drawer>
  );
}
