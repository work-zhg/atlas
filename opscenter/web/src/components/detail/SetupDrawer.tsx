"use client";

import { api, type Tenant } from "@atlas/ops-ui";
import { ErrorBox, errorText, FormDrawer } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { type SetupSelection, SetupSwitches, useSetupItems } from "@/components/setup";

export function SetupDrawer({ tenant, onStarted, onClose }: { tenant: Tenant; onStarted: () => void; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const q = useSetupItems();
  const [chosen, setChosen] = useState<SetupSelection>({});
  const [busy, setBusy] = useState(false);
  const picked: SetupSelection = Object.fromEntries(
    Object.entries(chosen)
      .map(([system, sw]) => [system, Object.fromEntries(Object.entries(sw).filter(([, on]) => on))] as const)
      .filter(([, sw]) => Object.keys(sw).length > 0),
  );

  async function start() {
    setBusy(true);
    try {
      await api.post(`/tenants/${tenant.id}/setup`, { setup: picked });
      await qc.invalidateQueries({ queryKey: ["tenant", tenant.id] });
      message.success(t("setup.started"));
      onStarted();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer
      title={t("tenant.addSetup")}
      width={440}
      okText={t("setup.start")}
      busy={busy}
      disabled={!Object.keys(picked).length}
      onClose={onClose}
      onSubmit={() => void start()}
    >
      <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      {q.data && (
        <SetupSwitches
          items={q.data.items.map((i) => ({ ...i, default_on: false }))}
          unavailable={q.data.unavailable}
          value={chosen}
          onChange={setChosen}
        />
      )}
      <p className="ops-sub">{t("setup.note")}</p>
    </FormDrawer>
  );
}
