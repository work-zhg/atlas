"use client";

import { errorText } from "@atlas/ui";
import { App } from "antd";

import { type ScheduledTask, type TaskFire, useTaskActions } from "@/api/scheduled-tasks";
import { t } from "@/i18n";

export function useTaskCommands() {
  const { message, modal } = App.useApp();
  const actions = useTaskActions();
  const onError = (e: Error) => void message.error(errorText(e));
  return {
    toggling: (id: string) => actions.toggle.isPending && actions.toggle.variables.id === id,
    starting: (id: string) => actions.run.isPending && actions.run.variables === id,
    toggle: (task: ScheduledTask, on: boolean) => actions.toggle.mutate({ id: task.id, on }, { onError }),
    run: (task: ScheduledTask) => actions.run.mutate(task.id, { onSuccess: () => message.success(t("task.started")), onError }),
    copy: (task: ScheduledTask, done?: (id: string) => void) =>
      actions.copy.mutate(task.id, {
        onSuccess: (copied) => {
          message.success(t("task.copied", { name: copied.name }));
          done?.(copied.id);
        },
        onError,
      }),
    remove: (task: ScheduledTask, done?: () => void) =>
      modal.confirm({
        title: t("common.confirmDelete", { name: task.name }),
        content: t("task.deleteNote"),
        okText: t("common.delete"),
        okButtonProps: { danger: true },
        onOk: () => actions.remove.mutateAsync(task.id).then(() => done?.(), onError),
      }),
    cancelRun: (fire: TaskFire) =>
      modal.confirm({
        title: t("task.confirmCancelRun"),
        content: t("task.cancelRunNote"),
        okText: t("task.cancelRun"),
        okButtonProps: { danger: true },
        cancelText: t("common.back"),
        onOk: () => (fire.run_id ? actions.cancelRun.mutateAsync(fire.run_id).then(() => undefined, onError) : undefined),
      }),
  };
}
