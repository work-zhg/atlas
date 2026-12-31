"use client";

import { DataTable, ErrorBox, ListToolbar, PageHead, PAGE_SIZE, RowActions, usePaging } from "@atlas/ui";
import { Alert, Button, Segmented, Skeleton, Switch, Tabs, Tag } from "antd";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type ReactNode, useState } from "react";

import { useDevices } from "@/api/devices";
import { useChannels } from "@/api/notifications";
import { type FireShow, type ScheduledTask, type TaskFire, useScheduledTask, useTaskFires, useTaskNotifications } from "@/api/scheduled-tasks";
import { Markdown } from "@/components/Markdown";
import { PageFrame } from "@/components/PageFrame";
import { Delivered } from "@/features/notifications/Delivered";
import { NotificationState, NotificationTag } from "@/features/notifications/tags";
import { t } from "@/i18n";
import { toMinute } from "@/lib/time";
import { compactNumber } from "@atlas/chat-ui/src/lib/format";
import { APPROVAL_MODE_LABEL } from "@atlas/chat-ui/src/lib/labels";

import { atZone, ruleText, zoneName } from "./rule";
import { useTaskCommands } from "./useTaskCommands";
import { fireState, fireText, pausedText, spent, triggerText } from "./words";
import styles from "./tasks.module.css";

type Shown = "all" | FireShow;

const SHOWN: { value: Shown; label: string }[] = [
  { value: "all", label: t("common.all") },
  { value: "notified", label: t("task.withNotice") },
  { value: "attention", label: t("task.attention") },
];

const TABS = ["fires", "notifications", "settings"] as const;
type Tab = (typeof TABS)[number];

function Banner({ task, onCancelRun }: { task: ScheduledTask; onCancelRun: (fire: TaskFire) => void }) {
  const { last } = task;
  if (last?.status === "waiting") {
    return (
      <Alert
        type="warning"
        showIcon
        className={styles.banner}
        message={t("task.waitingSince", { time: toMinute(last.due_at) })}
        description={t("task.waitingNote")}
        action={
          <div className={styles.bannerActions}>
            <Link href={`/chat/${last.thread_id}`}>
              <Button type="primary" size="small" tabIndex={-1}>
                {t("task.handle")}
              </Button>
            </Link>
            <Button size="small" onClick={() => onCancelRun(last)}>
              {t("task.cancelRun")}
            </Button>
          </div>
        }
      />
    );
  }
  const why = pausedText(task);
  if (!why) return null;
  if (task.paused_because === "once_done") return <Alert type="info" showIcon className={styles.banner} message={why} />;
  return <Alert type="error" showIcon className={styles.banner} message={t("task.pausedBecause", { reason: why })} />;
}

function OfflineBanner({ deviceId }: { deviceId: string }) {
  const device = useDevices().data?.data.find((one) => one.id === deviceId);
  if (device?.status !== "offline") return null;
  return (
    <Alert
      type="info"
      showIcon
      className={styles.banner}
      message={t("task.offlineNote", { name: device.name })}
      action={<Link href="/devices">{t("nav.myDevices")}</Link>}
    />
  );
}

function Fact({ label, children, sub }: { label: string; children: ReactNode; sub?: ReactNode }) {
  return (
    <div className={styles.fact}>
      <span className={styles.faint}>{label}</span>
      <b>{children}</b>
      {sub && <span className={styles.faint}>{sub}</span>}
    </div>
  );
}

function Fires({ id }: { id: string }) {
  const router = useRouter();
  const [shown, setShown] = useState<Shown>("all");
  const paging = usePaging(shown);
  const firesQ = useTaskFires(id, paging.page, PAGE_SIZE, shown === "all" ? undefined : shown);
  return (
    <>
      <ListToolbar>
        <Segmented<Shown> value={shown} options={SHOWN} onChange={setShown} />
      </ListToolbar>
      <DataTable<TaskFire>
        rowKey="id"
        dataSource={firesQ.data?.data}
        loading={firesQ.isPending}
        error={firesQ.error}
        onRetry={() => void firesQ.refetch()}
        pagination={paging.pagination(firesQ.data?.total)}
        empty={shown === "all" ? t("task.neverRan") : t("task.noMatchFires")}
        onOpen={(fire) => fire.thread_id && router.push(`/chat/${fire.thread_id}`)}
        columns={[
          {
            title: t("common.time"),
            width: 190,
            render: (_, fire) => (
              <>
                {fire.thread_id ? <Link href={`/chat/${fire.thread_id}`}>{toMinute(fire.due_at)}</Link> : toMinute(fire.due_at)}
                <div className={styles.faint}>{triggerText(fire)}</div>
              </>
            ),
          },
          {
            title: t("common.status"),
            width: 120,
            render: (_, fire) => {
              const state = fireState(fire);
              return <Tag color={state.color}>{state.label}</Tag>;
            },
          },
          { title: t("task.result"), minWidth: 260, render: (_, fire) => <div className={styles.said}>{fireText(fire)}</div> },
          { title: t("task.took"), width: 110, render: (_, fire) => spent(fire.seconds) },
          { title: t("task.tokens"), width: 100, align: "right", render: (_, fire) => compactNumber(fire.tokens) },
        ]}
      />
    </>
  );
}

function Notices({ id }: { id: string }) {
  const paging = usePaging();
  const noticesQ = useTaskNotifications(id, paging.page, PAGE_SIZE);
  return (
    <DataTable
      rowKey="id"
      dataSource={noticesQ.data?.data}
      loading={noticesQ.isPending}
      error={noticesQ.error}
      onRetry={() => void noticesQ.refetch()}
      pagination={paging.pagination(noticesQ.data?.total)}
      empty={t("notify.none")}
      columns={[
        { title: t("common.time"), width: 150, render: (_, n) => toMinute(n.sent_at) },
        {
          title: t("task.notice"),
          minWidth: 280,
          render: (_, n) => (
            <div className={styles.noticeCell}>
              <NotificationTag notification={n} />
              <span className={styles.said}>
                {n.thread_id ? <Link href={`/chat/${n.thread_id}`}>{n.items.map((i) => i.title).join(t("common.listSeparator"))}</Link> : n.items.map((i) => i.title).join(t("common.listSeparator"))}
              </span>
            </div>
          ),
        },
        { title: t("notify.delivery"), minWidth: 220, render: (_, n) => <Delivered notification={n} /> },
        { title: t("common.status"), width: 100, render: (_, n) => <NotificationState notification={n} /> },
      ]}
    />
  );
}

function Settings({ task }: { task: ScheduledTask }) {
  const rules = [
    t("task.onResult"),
    t("task.onWaiting"),
    task.notice.on_failed && t("task.onFailed"),
    task.notice.every_run && t("task.everyRun"),
  ].filter(Boolean);
  return (
    <div className={styles.settings}>
      <section>
        <h3>{t("task.instructions")}</h3>
        <div className={styles.instructions}>
          <Markdown>{task.instructions}</Markdown>
        </div>
      </section>
      <section>
        <h3>{t("task.how")}</h3>
        <dl className={styles.facts}>
          <dt>{t("common.model")}</dt>
          <dd>{task.model ?? t("task.sameAsAgent")}</dd>
          <dt>{t("task.mode")}</dt>
          <dd>{task.approval_mode ? APPROVAL_MODE_LABEL[task.approval_mode] : t("task.sameAsAgent")}</dd>
          <dt>{t("task.folder")}</dt>
          <dd>{t("task.folderShared", { dir: task.workspace_dir })}</dd>
          <dt>{t("task.noticeWhen")}</dt>
          <dd>{rules.join(t("common.listSeparator"))}</dd>
          <dt>{t("task.timezone")}</dt>
          <dd>{zoneName(task.timezone)}</dd>
        </dl>
      </section>
    </div>
  );
}

export function TaskDetailPage({ id }: { id: string }) {
  const router = useRouter();
  const asked = useSearchParams().get("tab");
  const tab: Tab = TABS.find((one) => one === asked) ?? "fires";
  const taskQ = useScheduledTask(id);
  const commands = useTaskCommands();
  const { nameOf } = useChannels();
  const task = taskQ.data;

  if (!task) {
    return (
      <PageFrame head={<PageHead back="/tasks" title={t("task.title")} />}>
        {taskQ.isPending ? <Skeleton active paragraph={{ rows: 8 }} /> : <ErrorBox error={taskQ.error} onRetry={() => void taskQ.refetch()} />}
      </PageFrame>
    );
  }
  const busy = task.last !== null && ["pending", "running", "waiting"].includes(task.last.status);
  return (
    <PageFrame
      head={
        <PageHead
          back="/tasks"
          title={task.name}
          extra={
            <>
              <label className={styles.enable}>
                {t("common.enable")}
                <Switch checked={task.enabled} loading={commands.toggling(task.id)} onChange={(on) => commands.toggle(task, on)} />
              </label>
              <Button loading={commands.starting(task.id)} disabled={busy} title={busy ? t("fireReason.busy") : undefined} onClick={() => commands.run(task)}>
                {t("task.runNow")}
              </Button>
              <Button onClick={() => router.push(`/tasks/${task.id}/edit`)}>{t("common.edit")}</Button>
              <RowActions
                items={[
                  { key: "copy", label: t("common.copy"), onClick: () => commands.copy(task, (copied) => router.push(`/tasks/${copied}`)) },
                  { key: "delete", label: t("common.delete"), danger: true, onClick: () => commands.remove(task, () => router.push("/tasks")) },
                ]}
              />
            </>
          }
        />
      }
    >
      <Banner task={task} onCancelRun={commands.cancelRun} />
      {task.enabled && task.device && <OfflineBanner deviceId={task.device.id} />}
      <div className={styles.summary}>
        <Fact label={t("task.when")} sub={task.next_at && t("task.nextAt", { time: atZone(task.next_at, task.timezone) })}>
          {ruleText(task.time)}
        </Fact>
        <Fact label={t("common.agent")} sub={task.device?.name}>
          <Link href={`/agents/${task.agent.id}`}>{task.agent.name}</Link>
        </Fact>
        <Fact label={t("task.noticeTo")}>{[t("task.inApp"), ...task.notice.channels.map(nameOf)].join(t("common.listSeparator"))}</Fact>
      </div>
      <Tabs
        activeKey={tab}
        onChange={(to) => router.replace(to === "fires" ? `/tasks/${id}` : `/tasks/${id}?tab=${to}`)}
        items={[
          { key: "fires", label: t("task.fires"), children: <Fires id={id} /> },
          { key: "notifications", label: t("task.notifications"), children: <Notices id={id} /> },
          { key: "settings", label: t("task.settings"), children: <Settings task={task} /> },
        ]}
      />
    </PageFrame>
  );
}
