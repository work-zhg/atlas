"use client";

import { allActiveTenantIds, useTenants } from "@atlas/ops-ui";
import { errorText, useDebounced } from "@atlas/ui";
import { App, Form, Modal, Radio, Select } from "antd";
import { type ReactNode, useState } from "react";

import { t } from "@/i18n";
import { gateway } from "@/lib/api";
import type { OpsMarketModel } from "@/lib/types";

export function OfferModal({ model: m, onClose }: { model: OpsMarketModel; onClose: () => void }) {
  const { message } = App.useApp();
  const [typed, setTyped] = useState("");
  const tenants = useTenants({ q: useDebounced(typed.trim(), 300), state: "active", limit: 50 });
  const [scope, setScope] = useState<"some" | "all">("some");
  const [picked, setPicked] = useState<{ value: string; label: ReactNode }[]>([]);
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    try {
      const chosen = scope === "all" ? await allActiveTenantIds() : picked.map((p) => p.value);
      const out = await gateway.post(`/market/models/${m.id}/offer`, { tenants: chosen });
      message.success(out.skipped ? t("offer.addedAndSkipped", { count: out.added, skipped: out.skipped }) : t("offer.added", { count: out.added }));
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
      title={t("offer.title", { name: m.display_name })}
      okText={t("common.add")}
      okButtonProps={{ disabled: scope === "some" && !picked.length }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => void submit()}
    >
      <Form layout="vertical">
        <Form.Item label={t("common.scope")}>
          <Radio.Group
            value={scope}
            onChange={(e) => setScope(e.target.value as "some" | "all")}
            options={[
              { value: "some", label: t("offer.selected") },
              { value: "all", label: t("offer.all") },
            ]}
          />
        </Form.Item>
        {scope === "some" && (
          <Form.Item label={t("common.organization")}>
            <Select
              mode="multiple"
              labelInValue
              placeholder={t("offer.search")}
              loading={tenants.isFetching}
              value={picked}
              onChange={setPicked}
              filterOption={false}
              onSearch={setTyped}
              options={(tenants.data?.data ?? []).map((one) => ({ value: one.id, label: t("offer.option", { name: one.name, code: one.code }) }))}
            />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}
