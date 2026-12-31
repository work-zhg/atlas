"use client";

import { ErrorBox } from "@atlas/ui";
import { Checkbox, Form, Tag } from "antd";
import Link from "next/link";

import { useChannels, useNotificationSettings } from "@/api/notifications";
import { t } from "@/i18n";
import { MESSAGE_UI_BASE } from "@/lib/http";

import type { TaskForm } from "./form";
import styles from "./tasks.module.css";

export function NoticeFields({ form, channels, onChange }: { form: TaskForm; channels: string[]; onChange: (part: Partial<TaskForm>) => void }) {
  const known = useChannels();
  const quiet = useNotificationSettings().data?.quiet_hours;
  const flip = (code: string, on: boolean) => onChange({ channels: on ? [...channels, code] : channels.filter((c) => c !== code) });
  return (
    <Form layout="vertical">
      <Form.Item label={t("task.noticeWhen")} style={{ marginBottom: 16 }}>
        <div className={styles.checks}>
          <Checkbox checked disabled>
            {t("task.onResult")}
          </Checkbox>
          <Checkbox checked disabled>
            {t("task.onWaiting")}
          </Checkbox>
          <Checkbox checked={form.onFailed} onChange={(e) => onChange({ onFailed: e.target.checked })}>
            {t("task.onFailed")}
          </Checkbox>
          <Checkbox checked={form.everyRun} onChange={(e) => onChange({ everyRun: e.target.checked })}>
            {t("task.everyRun")}
          </Checkbox>
        </div>
      </Form.Item>
      <Form.Item label={t("task.noticeTo")} style={{ marginBottom: 0 }}>
        <ErrorBox error={known.failed?.error} onRetry={() => void known.failed?.refetch()} />
        <div className={styles.checks}>
          <Checkbox checked disabled>
            {t("task.inApp")}
          </Checkbox>
          {known.all.map((a) =>
            a.linked ? (
              <Checkbox key={a.channel} checked={channels.includes(a.channel)} onChange={(e) => flip(a.channel, e.target.checked)}>
                {a.channel_name}
              </Checkbox>
            ) : (
              <span key={a.channel}>
                <Checkbox checked={false} disabled>
                  {a.channel_name}
                </Checkbox>
                <a href={MESSAGE_UI_BASE} target="_blank" rel="noopener noreferrer">
                  {t("notify.link")}
                </a>
              </span>
            ),
          )}
        </div>
        {quiet && (
          <div className={styles.quiet}>
            <Tag>{t("notify.quietHours")}</Tag>
            {quiet.start}–{quiet.end}
            <Link href="/me?tab=notifications">{t("common.edit")}</Link>
          </div>
        )}
      </Form.Item>
    </Form>
  );
}
