"use client";

import { errorText } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Input } from "antd";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import type { User } from "@/lib/types";

import { showOnce, useLoginInfo } from "./common";

export function useUserActions() {
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const loginInfo = useLoginInfo();
  const done = (text: string) => {
    qc.invalidateQueries({ queryKey: ["users"] });
    qc.invalidateQueries({ queryKey: ["user"] });
    message.success(text);
  };
  const run = useMutation({
    mutationFn: (call: () => Promise<unknown>) => call(),
    onError: (e) => message.error(errorText(e)),
  });
  return {
    pending: run.isPending,
    disable(u: User) {
      let reason = "";
      modal.confirm({
        title: t("user.disableTitle", { name: u.name }),
        content: (
          <div>
            <p>{t("user.disableEffect")}</p>
            <Input placeholder={t("user.disableReason")} onChange={(e) => (reason = e.target.value)} />
          </div>
        ),
        okText: t("common.disable"),
        okButtonProps: { danger: true },
        onOk: () => run.mutateAsync(() => api.post(`/users/${u.id}/disable`, { reason })).then(() => done(t("user.disabledDone", { name: u.name }))),
      });
    },
    enable: (u: User) => run.mutateAsync(() => api.post(`/users/${u.id}/enable`)).then(() => done(t("user.enabledDone", { name: u.name }))),
    unlock: (u: User) => run.mutateAsync(() => api.post(`/users/${u.id}/unlock`)).then(() => done(t("user.unlockedDone", { name: u.name }))),
    reset(u: User) {
      modal.confirm({
        title: t("user.resetTitle", { name: u.name }),
        content: t("user.resetEffect"),
        okText: t("common.reset"),
        onOk: async () => {
          let password = "";
          await run.mutateAsync(async () => {
            password = (await api.post(`/users/${u.id}/reset-password`)).temp_password;
          });
          qc.invalidateQueries({ queryKey: ["user"] });
          showOnce(modal, t("user.resetDone", { name: u.name }), loginInfo(u.account, password), t("user.tempOnceReset"));
        },
      });
    },
  };
}

