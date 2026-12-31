"use client";

import type { RuleRow } from "@atlas/api-types/monitoring";
import type { RowAction } from "@atlas/ui";
import { App } from "antd";

import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { api } from "@/lib/api";

export type ManagedRule = Pick<RuleRow, "rule_uuid" | "name" | "state" | "builtin" | "customized"> & { revision?: number };

export function useRuleActions() {
  const { modal } = App.useApp();
  const act = useAct();

  const disable = (rule: ManagedRule) =>
    modal.confirm({
      title: t("common.confirmDisable", { name: rule.name }),
      content: rule.builtin ? t("rule.disableBuiltinEffect") : t("rule.disableEffect"),
      okText: t("common.disable"),
      onOk: () => act(() => api.post(`/rules/${rule.rule_uuid}/disable`), t("common.disabled")),
    });

  const restore = (rule: ManagedRule) =>
    modal.confirm({
      title: t("rule.confirmRestore", { name: rule.name }),
      content: t("rule.restoreEffect"),
      okText: t("rule.restore"),
      onOk: () =>
        act(async () => {
          const revision = rule.revision ?? (await api.get(`/rules/${rule.rule_uuid}`)).revision;
          await api.post(`/rules/${rule.rule_uuid}/restore`, { revision });
        }, t("rule.restored")),
    });

  const remove = (rule: ManagedRule, gone?: () => void) =>
    modal.confirm({
      title: t("common.confirmDelete", { name: rule.name }),
      content: t("rule.deleteEffect"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: async () => {
        if (await act(() => api.del(`/rules/${rule.rule_uuid}`), t("common.deleted"))) gone?.();
      },
    });

  return (rule: ManagedRule, { full, versions, gone }: { full?: string; versions: () => void; gone?: () => void }): (RowAction | false)[] => [
    rule.state !== "draft" && { key: "versions", label: t("version.title"), onClick: versions },
    { key: "copy", label: t("common.copy"), disabled: !!full, hint: full, onClick: () => void act(() => api.post(`/rules/${rule.rule_uuid}/copy`), t("rule.copied")) },
    rule.state === "on" && { key: "disable", label: t("common.disable"), onClick: () => void disable(rule) },
    rule.state === "off" && { key: "enable", label: t("common.enable"), onClick: () => void act(() => api.post(`/rules/${rule.rule_uuid}/enable`), t("common.enabled")) },
    rule.builtin && rule.customized && { key: "restore", label: t("rule.restore"), onClick: () => void restore(rule) },
    !rule.builtin && { key: "delete", label: t("common.delete"), danger: true, onClick: () => void remove(rule, gone) },
  ];
}
