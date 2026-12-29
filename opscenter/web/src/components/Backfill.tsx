"use client";

import { api, useSystems, withCapability } from "@atlas/ops-ui";
import { errorText } from "@atlas/ui";
import { App, Form, Modal, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";

export function Backfill({ onClose }: { onClose: () => void }) {
  const { message } = App.useApp();
  const { data } = useSystems();
  const [system, setSystem] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function start() {
    setBusy(true);
    try {
      const out = await api.post(`/systems/${system}/backfill`);
      message.success(
        t("backfill.started", { count: out.started }) + (out.skipped.length ? t("backfill.skipped", { names: out.skipped.join(t("common.listSeparator")) }) : ""),
      );
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title={t("tenant.backfill")}
      okText={t("backfill.start")}
      okButtonProps={{ disabled: !system }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => void start()}
    >
      <p>{t("backfill.about")}</p>
      <Form layout="vertical">
        <Form.Item label={t("backfill.system")}>
          <Select
            showSearch
            optionFilterProp="label"
            placeholder={t("backfill.choose")}
            value={system}
            onChange={setSystem}
            options={withCapability(data, "lifecycle").map((s) => ({
              value: s.code,
              label: s.key_configured ? s.name : t("backfill.noKey", { name: s.name }),
              disabled: !s.key_configured,
            }))}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
