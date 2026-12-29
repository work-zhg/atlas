"use client";

import type { OpsMarketModelOut } from "@atlas/api-types/modelgateway";
import { NO_WRITE } from "@atlas/ops-ui";
import { DataTable, errorText, NameCell } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Drawer, Switch } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { KEY, market, SAVED, useCan, useModels } from "./api";

export function ModelsDrawer({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const can = useCan("modelgateway");
  const q = useModels();
  const [busy, setBusy] = useState<string | null>(null);

  async function toggle(m: OpsMarketModelOut, on: boolean) {
    setBusy(m.id);
    try {
      await market.patch(`/market/models/${m.id}`, { default_adopt: on });
      await qc.invalidateQueries({ queryKey: KEY.models });
      message.success(SAVED);
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Drawer open title={t("template.models")} width={560} onClose={onClose}>
      <DataTable<OpsMarketModelOut>
        inset
        rowKey="id"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.filter((m) => m.status === "listed")}
        empty={t("models.noneInMarket")}
        columns={[
          { title: t("common.model"), render: (_, m) => <NameCell name={m.display_name} sub={m.name} mono /> },
          {
            title: t("models.addByDefault"),
            width: 100,
            render: (_, m) => (
              <Switch
                checked={m.default_adopt}
                loading={busy === m.id}
                disabled={!can.write}
                title={can.write ? undefined : NO_WRITE}
                aria-label={t("models.addThisByDefault", { name: m.display_name })}
                onChange={(on) => void toggle(m, on)}
              />
            ),
          },
        ]}
      />
    </Drawer>
  );
}
