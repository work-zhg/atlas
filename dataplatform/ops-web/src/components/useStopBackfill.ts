import { errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App } from "antd";

import { pipeline } from "@/lib/api";

export function useStopBackfill() {
  const qc = useQueryClient();
  const { modal, message } = App.useApp();
  return (id: string) =>
    modal.confirm({
      title: "停止补数任务？",
      content: "已完成的日期保留，未开始的日期不再执行。",
      okText: "停止",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await pipeline.post(`/pipeline/backfills/${id}/cancel`);
          message.success("已停止");
        } catch (e) {
          message.error(errorText(e));
        }
        await qc.invalidateQueries({ queryKey: ["pipeline"] });
      },
    });
}
