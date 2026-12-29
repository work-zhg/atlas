"use client";

import { errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Modal } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import type { GrantRow } from "@/lib/types";

import { SubjectPicker, toSubjects, type SubjectValue } from "./common";

export function useGrantMutations() {
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["grants"] });
    qc.invalidateQueries({ queryKey: ["subject-grants"] });
    qc.invalidateQueries({ queryKey: ["positions"] });
    qc.invalidateQueries({ queryKey: ["role"] });
  };
  return {
    revoke(g: GrantRow) {
      modal.confirm({
        title: t("grant.revoke"),
        content: t("grant.confirmRevoke", { who: g.target.name, what: g.subject.name, covered: g.covered }),
        okText: t("common.revoke"),
        okButtonProps: { danger: true },
        onOk: async () => {
          try {
            await api.del(`/grants/${g.id}`);
            refresh();
            message.success(t("common.revoked"));
          } catch (e) {
            message.error(errorText(e));
          }
        },
      });
    },
    async toggleSub(g: GrantRow) {
      try {
        await api.patch(`/grants/${g.id}`, { include_sub: !g.include_sub });
        refresh();
        message.success(g.include_sub ? t("grant.nowOnlyThis") : t("grant.nowWithChildren"));
      } catch (e) {
        message.error(errorText(e));
      }
    },
    refresh,
  };
}


export function GrantToModal({ kind, target, onClose }: { kind: "role" | "position"; target: { id: string; name: string }; onClose: () => void }) {
  const { message } = App.useApp();
  const actions = useGrantMutations();
  const [value, setValue] = useState<SubjectValue>({ depts: [], users: [], includeSub: true });
  async function ok() {
    const subjects = toSubjects(value);
    if (!subjects.length) return message.warning(t("data.chooseTargets"));
    try {
      const r = await api.post("/grants", { kind, target_ids: [target.id], subjects, include_sub: value.includeSub });
      actions.refresh();
      message.success(t("grant.addedMany", { added: r.added, more: r.updated ? t("grant.updatedMore", { updated: r.updated }) : "" }));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }
  return (
    <Modal open title={t("grant.dialogTitle", { kind: kind === "role" ? t("common.role") : t("position.one"), name: target.name })} onCancel={onClose} onOk={ok} okText={t("grant.title")} width={560}>
      <SubjectPicker digital value={value} onChange={setValue} />
      <div className="uc-muted" style={{ marginTop: 8 }}>
        {t("grant.existingNote")}
      </div>
    </Modal>
  );
}

