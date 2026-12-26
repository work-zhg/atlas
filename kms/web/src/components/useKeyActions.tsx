"use client";

import { errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Segmented } from "antd";
import { useState } from "react";

import { api } from "@/lib/api";
import { date, daysSince } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { KeyDetail, KeySummary, VersionRow } from "@/lib/types";

import { ConfirmInput } from "./common";

type Key = Pick<KeySummary, "id" | "code" | "primary_version" | "callers">;

const IN_USE_DAYS = 14;

export function useKeyActions() {
  const qc = useQueryClient();
  const { modal, message } = App.useApp();
  const { data: me } = useMe();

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
      title: `轮换「${k.code}」？`,
      content: `生成新的主版本 v${k.primary_version + 1}，历史数据仍可解密。`,
      okText: "轮换",
      onOk: () => run(() => api.post(`/keys/${k.id}/rotate`), "已生成新版本"),
    });

  const enable = (k: Key) => run(() => api.post(`/keys/${k.id}/enable`), "已启用");

  const disable = (k: Key) => {
    const callers = Object.keys(k.callers).join("、");
    confirmTyped(k, `停用「${k.code}」？`, "停用", <>停用后，{callers || "已授权的应用"}不能使用该密钥加密和解密，可重新启用。</>, () =>
      run(() => api.post(`/keys/${k.id}/disable`, { confirm: k.code }), "已停用"),
    );
  };

  const disableVersion = (k: Key, v: VersionRow) => {
    const used = daysSince(v.last_read);
    const inUse = used !== null && used < IN_USE_DAYS;
    modal.confirm({
      title: `停用版本 v${v.version}？`,
      content: (
        <>
          {inUse && <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={`最近解密时间为 ${date(v.last_read)}，仍有数据在使用该版本`} />}
          停用后，使用该版本加密的数据不能解密，可重新启用。
        </>
      ),
      okText: "停用",
      okButtonProps: { danger: true },
      onOk: () => run(() => api.post(`/keys/${k.id}/versions/${v.version}/disable`), "已停用"),
    });
  };

  const enableVersion = (k: Key, v: VersionRow) => run(() => api.post(`/keys/${k.id}/versions/${v.version}/enable`), "已启用");

  const cancelDestroy = (k: Key, v: VersionRow) => run(() => api.post(`/keys/${k.id}/versions/${v.version}/cancel-destroy`), "已取消销毁");

  const destroyVersion = (k: Key, v: VersionRow) => {
    const [least, most] = me?.destroy_days ?? [7, 30];
    let days = most;
    confirmTyped(
      k,
      `计划销毁版本 v${v.version}？`,
      "计划销毁",
      <>
        <p style={{ marginTop: 0 }}>销毁后，使用该版本加密的数据永久不能解密。</p>
        {v.denied_since_disabled > 0 && <Alert type="warning" showIcon style={{ marginBottom: 12 }} message="停用后仍有应用请求该版本，请确认数据已重新加密" />}
        <DaysPicker least={least} most={most} onChange={(d) => (days = d)} />
      </>,
      () => run(() => api.post(`/keys/${k.id}/versions/${v.version}/schedule-destroy`, { days, confirm: k.code }), "已计划销毁"),
    );
  };

  return { rotate, enable, disable, disableVersion, enableVersion, destroyVersion, cancelDestroy };
}

function DaysPicker({ least, most, onChange }: { least: number; most: number; onChange: (days: number) => void }) {
  const [days, setDays] = useState(most);
  const choices = [...new Set([least, 14, most])].filter((d) => d >= least && d <= most);
  return (
    <div className="kms-row">
      等待期
      <Segmented
        value={days}
        options={choices.map((d) => ({ value: d, label: `${d} 天` }))}
        onChange={(d) => {
          setDays(d);
          onChange(d);
        }}
      />
    </div>
  );
}
