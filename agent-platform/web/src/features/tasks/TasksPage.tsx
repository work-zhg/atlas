"use client";

import { DataTable, EmptyState, Icon, ListToolbar, NameCell, PageHead, PAGE_SIZE, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Alert, Button, Segmented, Switch, Tag } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useChannels, useUnread } from "@/api/notifications";
import { type ScheduledTask, type TaskState, useScheduledTasks } from "@/api/scheduled-tasks";
import { PageFrame } from "@/components/PageFrame";
import { t } from "@/i18n";
import { toMinute } from "@/lib/time";

import { ruleText } from "./rule";
import { TemplatePicker } from "./TemplatePicker";
import { useTaskCommands } from "./useTaskCommands";
import { fireState, fireText, pausedText } from "./words";
import styles from "./tasks.module.css";

type Shown = "all" | TaskState;

const SHOWN: { value: Shown; label: string }[] = [
  { value: "all", label: t("common.all") },
  { value: "enabled", label: t("common.enabled") },
  { value: "paused", label: t("task.paused") },
  { value: "attention", label: t("task.attention") },
];

function LastFire({ task }: { task: ScheduledTask }) {
  const { last } = task;
  if (!last) return <span className={styles.faint}>{t("task.neverRan")}</span>;
  const state = fireState(last);
  return (
    <div>
      <Tag color={state.color}>{state.label}</Tag>
      <span className={styles.faint}>{toMinute(last.due_at)}</span>
      <div className={styles.said}>{fireText(last)}</div>
    </div>
  );
}

function NextRun({ task }: { task: ScheduledTask }) {
  if (task.next_at) return <>{toMinute(task.next_at)}</>;
  return <span className={styles.faint}>{pausedText(task) ?? t("task.paused")}</span>;
}

function WaitingNotice({ tasks, onShowAll }: { tasks: ScheduledTask[]; onShowAll: () => void }) {
  const count = useUnread().data?.tasks_waiting ?? 0;
  if (!count) return null;
  const only = count === 1 ? tasks.find((one) => one.last?.status === "waiting") : undefined;
  return (
    <Alert
      type="warning"
      showIcon
      className={styles.banner}
      message={
        only?.last ? t("task.waitingFor", { name: only.name, time: toMinute(only.last.due_at) }) : t("task.waitingCount", { count })
      }
      action={only?.last ? <Link href={`/chat/${only.last.thread_id}`}>{t("task.handle")}</Link> : <a onClick={onShowAll}>{t("common.view")}</a>}
    />
  );
}

export function TasksPage() {
  const router = useRouter();
  const [typed, setTyped] = useState("");
  const [shown, setShown] = useState<Shown>("all");
  const [picking, setPicking] = useState(false);
  const q = useDebounced(typed.trim(), 300);
  const paging = usePaging(`${shown}|${q}`);
  const tasksQ = useScheduledTasks(paging.page, PAGE_SIZE, { state: shown === "all" ? undefined : shown, q: q || undefined });
  const { nameOf } = useChannels();
  const commands = useTaskCommands();
  const tasks = tasksQ.data?.data;
  const filtered = Boolean(q) || shown !== "all";
  const create = (
    <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setPicking(true)}>
      {t("task.create")}
    </Button>
  );
  const blank = tasksQ.isSuccess && !filtered && tasksQ.data.total === 0;

  return (
    <PageFrame head={<PageHead title={t("task.title")} extra={!blank && create} />}>
      {blank ? (
        <EmptyState action={create}>{t("task.none")}</EmptyState>
      ) : (
        <>
          {shown !== "attention" && <WaitingNotice tasks={tasks ?? []} onShowAll={() => setShown("attention")} />}
          <ListToolbar>
            <SearchInput value={typed} onChange={setTyped} placeholder={t("task.search")} />
            <Segmented<Shown> value={shown} options={SHOWN} onChange={setShown} />
          </ListToolbar>
          <DataTable<ScheduledTask>
            rowKey="id"
            dataSource={tasks}
            loading={tasksQ.isPending}
            error={tasksQ.error}
            onRetry={() => void tasksQ.refetch()}
            pagination={paging.pagination(tasksQ.data?.total)}
            empty={filtered ? t("task.noMatch") : t("task.none")}
            onOpen={(task) => router.push(`/tasks/${task.id}`)}
            columns={[
              {
                title: t("task.name"),
                minWidth: 200,
                render: (_, task) => (
                  <NameCell
                    name={<Link href={`/tasks/${task.id}`}>{task.name}</Link>}
                    sub={[task.agent.name, task.device?.name].filter(Boolean).join(" · ")}
                  />
                ),
              },
              { title: t("task.when"), minWidth: 170, render: (_, task) => ruleText(task.time) },
              { title: t("task.next"), width: 150, render: (_, task) => <NextRun task={task} /> },
              { title: t("task.last"), minWidth: 240, render: (_, task) => <LastFire task={task} /> },
              {
                title: t("task.noticeTo"),
                width: 130,
                render: (_, task) => [t("task.inApp"), ...task.notice.channels.map(nameOf)].join(t("common.listSeparator")),
              },
              {
                title: t("common.enable"),
                width: 80,
                render: (_, task) => (
                  <Switch
                    size="small"
                    aria-label={t("task.enableOf", { name: task.name })}
                    checked={task.enabled}
                    loading={commands.toggling(task.id)}
                    onChange={(on) => commands.toggle(task, on)}
                  />
                ),
              },
              {
                title: t("common.actions"),
                width: 70,
                render: (_, task) => (
                  <RowActions
                    items={[
                      { key: "run", label: t("task.runNow"), loading: commands.starting(task.id), onClick: () => commands.run(task) },
                      { key: "edit", label: t("common.edit"), onClick: () => router.push(`/tasks/${task.id}/edit`) },
                      { key: "copy", label: t("common.copy"), onClick: () => commands.copy(task) },
                      { key: "delete", label: t("common.delete"), danger: true, onClick: () => commands.remove(task) },
                    ]}
                  />
                ),
              },
            ]}
          />
        </>
      )}
      {picking && <TemplatePicker onClose={() => setPicking(false)} />}
    </PageFrame>
  );
}
