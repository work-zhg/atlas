"use client";

import { App } from "antd";

import { t } from "@/i18n";
import type { Chart, Dashboard } from "@/lib/types";

export function useConfirmPublish() {
  const { modal } = App.useApp();
  return async (board: Pick<Dashboard, "datasets">, charts: Chart[]): Promise<boolean> => {
    const hidden = charts.filter((c) => board.datasets[c.query.dataset]?.visibility === "private");
    if (!hidden.length) return true;
    return modal.confirm({
      title: t("dashboard.publishOne"),
      content: (
        <>
          <p>{t("dashboard.publishOpens")}</p>
          <p>{t("dashboard.publishHidden", { titles: hidden.map((c) => t("text.quoted", { text: c.title || t("text.untitled") })).join(t("common.listSeparator")) })}</p>
        </>
      ),
      okText: t("common.publish"),
    });
  };
}
