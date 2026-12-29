import { errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App } from "antd";

import { t } from "@/i18n";
import { pipeline } from "@/lib/api";

export function useStopBackfill() {
  const qc = useQueryClient();
  const { modal, message } = App.useApp();
  return (id: string) =>
    modal.confirm({
      title: t("backfill.confirmStop"),
      content: t("backfill.stopEffect"),
      okText: t("common.stop"),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await pipeline.post(`/pipeline/backfills/${id}/cancel`);
          message.success(t("run.stopped"));
        } catch (e) {
          message.error(errorText(e));
        }
        await qc.invalidateQueries({ queryKey: ["pipeline"] });
      },
    });
}
