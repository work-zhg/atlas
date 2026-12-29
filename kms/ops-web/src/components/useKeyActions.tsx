"use client";

import { errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Segmented } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { date, daysSince } from "@/lib/format";
import type { KeyDetail, KeySummary, VersionRow } from "@/lib/types";

import { ConfirmInput } from "./common";

type Key = Pick<KeySummary, "id" | "code" | "primary_version" | "callers">;

const IN_USE_DAYS = 14;

export function useKeyActions() {
  const qc = useQueryClient();
  const { modal, message } = App.useApp();

  async function run(work: () => Promise<KeyDetail>, done: string) {
    try {
      const detail = await work();
      qc.setQueryData(["key", detail.id], detail);
      message.success(done);
    } catch (e) {
      message.error(errorText(e));
    }
    await qc.invalidateQueries({ queryKey: ["keys"] });
  }

  function confirmTyped(k: Key, title: string, okText: string, body: React.ReactNode, work: () => Promise<void>) {
    const shown = modal.confirm({
      title,
      width: 480,
      okText,
      okButtonProps: { danger: true, disabled: true },
      onOk: work,
      content: (
        <>
          {body}
          <ConfirmInput code={k.code} onChange={(ok) => shown.update({ okButtonProps: { danger: true, disabled: !ok } })} />
        </>
      ),
    });
  }

  const rotate = (k: Key) =>
    modal.confirm({
      title: t("key.confirmRotate", { code: k.code }),
      content: t("key.rotateEffect", { version: k.primary_version + 1 }),
      okText: t("key.rotate"),
      onOk: () => run(() => api.post(`/keys/${k.id}/rotate`), t("key.rotated")),
    });

  const enable = (k: Key) => run(() => api.post(`/keys/${k.id}/enable`), t("common.enabled"));

  const disable = (k: Key) => {
    const callers = Object.keys(k.callers).join(t("common.listSeparator"));
    confirmTyped(k, t("key.confirmDisable", { code: k.code }), t("common.disable"), <>{t("key.disableEffect", { callers: callers || t("key.theCallers") })}</>, () =>
      run(() => api.post(`/keys/${k.id}/disable`, { confirm: k.code }), t("common.disabled")),
    );
  };

  const disableVersion = (k: Key, v: VersionRow) => {
    const used = daysSince(v.last_read);
    const inUse = used !== null && used < IN_USE_DAYS;
    modal.confirm({
      title: t("version.confirmDisable", { version: v.version }),
      content: (
        <>
          {inUse && <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={t("version.stillUsed", { time: date(v.last_read) })} />}
          {t("version.disableEffect")}
        </>
      ),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      onOk: () => run(() => api.post(`/keys/${k.id}/versions/${v.version}/disable`), t("common.disabled")),
    });
  };

  const enableVersion = (k: Key, v: VersionRow) => run(() => api.post(`/keys/${k.id}/versions/${v.version}/enable`), t("common.enabled"));

  const cancelDestroy = (k: Key, v: VersionRow) => run(() => api.post(`/keys/${k.id}/versions/${v.version}/cancel-destroy`), t("version.unscheduled"));

  const destroyVersion = (k: KeyDetail, v: VersionRow) => {
    const [least, most] = k.destroy_days;
    let days = most;
    confirmTyped(
      k,
      t("version.confirmSchedule", { version: v.version }),
      t("version.schedule"),
      <>
        <p style={{ marginTop: 0 }}>{t("version.scheduleEffect")}</p>
        {v.denied_since_disabled > 0 && <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={t("version.stillRequested")} />}
        <DaysPicker least={least} most={most} onChange={(d) => (days = d)} />
      </>,
      () => run(() => api.post(`/keys/${k.id}/versions/${v.version}/schedule-destroy`, { days, confirm: k.code }), t("version.scheduled")),
    );
  };

  return { rotate, enable, disable, disableVersion, enableVersion, destroyVersion, cancelDestroy };
}

function DaysPicker({ least, most, onChange }: { least: number; most: number; onChange: (days: number) => void }) {
  const [days, setDays] = useState(most);
  const choices = [...new Set([least, 14, most])].filter((d) => d >= least && d <= most);
  return (
    <div className="ops-row">
      {t("version.waiting")}
      <Segmented
        value={days}
        options={choices.map((d) => ({ value: d, label: t("version.days", { count: d }) }))}
        onChange={(d) => {
          setDays(d);
          onChange(d);
        }}
      />
    </div>
  );
}
