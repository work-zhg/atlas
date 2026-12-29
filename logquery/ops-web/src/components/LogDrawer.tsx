"use client";

import { copyText } from "@atlas/ui";
import { App, Button, Descriptions, Drawer, Tag } from "antd";
import dayjs from "dayjs";

import { t } from "@/i18n";
import { levelOf, type LogLine } from "@/lib/logs";

const LINKED: Record<string, string> = { request_id: t("log.requestId"), caused_by: t("log.upstreamId") };

export function LogDrawer({ line, onRequest, onClose }: { line: LogLine; onRequest: (id: string) => void; onClose: () => void }) {
  const { message } = App.useApp();
  const level = levelOf(line.level);
  const request = line.fields.request_id ?? line.fields.caused_by;
  const copy = async () => {
    if (await copyText(JSON.stringify({ at: line.at, level: line.level, service: line.service, message: line.message, ...line.fields }, null, 2))) message.success(t("common.copied"));
  };
  return (
    <Drawer
      open
      width={760}
      title={t("log.detail")}
      onClose={onClose}
      footer={
        <div className="ops-row" style={{ justifyContent: "flex-end" }}>
          <Button onClick={() => void copy()}>{t("common.copy")}</Button>
          {request && (
            <Button type="primary" onClick={() => onRequest(request)}>
              {t("log.sameRequest")}
            </Button>
          )}
        </div>
      }
    >
      <Descriptions
        column={1}
        items={[
          { key: "at", label: t("common.time"), children: dayjs(line.at).format("YYYY-MM-DD HH:mm:ss.SSS") },
          { key: "level", label: t("log.level"), children: <Tag color={level.tag}>{level.label}</Tag> },
          { key: "service", label: t("log.service"), children: line.service },
          ...Object.entries(line.fields).map(([name, value]) => ({ key: `f:${name}`, label: LINKED[name] ?? name, children: <span className="ops-mono">{value}</span> })),
        ]}
      />
      <div className="ops-subhead">{t("common.content")}</div>
      <pre className="ops-code" style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
        {line.message}
      </pre>
    </Drawer>
  );
}
