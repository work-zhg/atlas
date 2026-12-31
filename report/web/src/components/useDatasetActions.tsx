"use client";

import { UC_UI_BASE } from "@atlas/shell-ui";
import { errorText, type RowAction } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App } from "antd";

import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { api } from "@/lib/api";
import { datasetQuery } from "@/lib/hooks";
import type { DatasetBrief } from "@/lib/types";

type Target = Pick<DatasetBrief, "dataset_uuid" | "name" | "visibility" | "owned" | "removable">;

export function useDatasetActions(gone?: () => void) {
  const qc = useQueryClient();
  const act = useAct();
  const { message, modal } = App.useApp();

  const remove = async ({ dataset_uuid, name }: Target) => {
    try {
      const { charts } = await qc.fetchQuery({ ...datasetQuery(dataset_uuid), staleTime: 0 });
      modal.confirm({
        title: t("common.confirmDelete", { name }),
        content: charts ? t("dataset.deleteUsed", { count: charts }) : t("dataset.deleteUnused"),
        okText: t("common.delete"),
        okButtonProps: { danger: true },
        onOk: async () => {
          if (await act(() => api.del(`/datasets/${dataset_uuid}`), t("common.deleted"))) gone?.();
        },
      });
    } catch (e) {
      message.error(errorText(e));
    }
  };

  return (d: Target): (RowAction | false)[] => [
    d.visibility === "private" &&
      d.owned && {
        key: "grants",
        label: t("dataset.manageAccess"),
        onClick: () => window.open(`${UC_UI_BASE}/perm/data?type=ReportDataset&q=${encodeURIComponent(d.name)}`, "_blank", "noopener"),
      },
    d.removable && { key: "delete", label: t("common.delete"), danger: true, onClick: () => void remove(d) },
  ];
}
