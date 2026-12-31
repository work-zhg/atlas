"use client";

import type { TaskDraft } from "@atlas/chat-ui/src/lib/events";
import { useConversationReadOnly } from "@atlas/chat-ui/src/chat/readOnly";
import { ErrorBox, errorText, Icon } from "@atlas/ui";
import { App, Button, Tag } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useAgent } from "@/api/agents";
import { useDevices } from "@/api/devices";
import { useChannels } from "@/api/notifications";
import { type ScheduledTask, useSaveTask, useTaskOfDraft } from "@/api/scheduled-tasks";
import { t } from "@/i18n";

import { handOver } from "./handover";
import { atZone, ruleText } from "./rule";
import styles from "./tasks.module.css";

const keyOf = (id: string) => `atlas.task-draft-off.${id}`;

function useTurnedDown(id: string): [boolean, (off: boolean) => void] {
  const [off, setOff] = useState(false);
  useEffect(() => setOff(localStorage.getItem(keyOf(id)) !== null), [id]);
  return [
    off,
    (to) => {
      if (to) localStorage.setItem(keyOf(id), "1");
      else localStorage.removeItem(keyOf(id));
      setOff(to);
    },
  ];
}

function Created({ task }: { task: ScheduledTask }) {
  return (
    <section className={styles.draft} data-settled aria-label={t("task.title")}>
      <header>
        <Icon name="checkCircle" size={16} style={{ color: "var(--success)" }} />
        <b>{t("task.createdNamed", { name: task.name })}</b>
        <Link href={`/tasks/${task.id}`}>{t("notify.openTask")}</Link>
      </header>
      {task.next_at && <div className={styles.faint}>{t("task.nextAt", { time: atZone(task.next_at, task.timezone) })}</div>}
    </section>
  );
}

function Offer({ draft, onTurnDown }: { draft: TaskDraft; onTurnDown: () => void }) {
  const router = useRouter();
  const { message } = App.useApp();
  const readOnly = useConversationReadOnly();
  const agentQ = useAgent(draft.agent_id);
  const device = useDevices().data?.data.find((one) => one.id === draft.device_id);
  const { defaults, ready, nameOf } = useChannels();
  const save = useSaveTask(undefined);
  const { assumed, next, ...given } = draft;

  const create = () =>
    save.mutate(
      {
        id: draft.id,
        enabled: true,
        name: draft.name,
        agent_id: draft.agent_id,
        device_id: draft.device_id,
        instructions: draft.instructions,
        time: draft.time,
        timezone: draft.timezone,
        notice: { channels: defaults, on_failed: true, every_run: draft.every_run },
      },
      { onError: (e) => message.error(errorText(e)) },
    );

  return (
    <section className={styles.draft} aria-label={t("task.draft")}>
      <header>
        <Icon name="clock" size={16} />
        <b>{draft.name}</b>
        <Tag color="warning">{t("task.draftPending")}</Tag>
      </header>
      <dl className={styles.facts}>
        <dt>{t("task.when")}</dt>
        <dd>
          {ruleText(draft.time)}
          {next[0] && <div className={styles.faint}>{t("task.nextAt", { time: atZone(next[0], draft.timezone) })}</div>}
        </dd>
        <dt>{t("task.instructions")}</dt>
        <dd className={styles.draftText}>{draft.instructions}</dd>
        <dt>{t("common.agent")}</dt>
        <dd>{[agentQ.data?.name, device?.name].filter(Boolean).join(" · ") || "—"}</dd>
        <dt>{t("task.noticeTo")}</dt>
        <dd>
          {[t("task.inApp"), ...defaults.map(nameOf)].join(t("common.listSeparator"))}
          {draft.every_run && <div className={styles.faint}>{t("task.everyRun")}</div>}
        </dd>
        {assumed.length > 0 && (
          <>
            <dt>{t("task.assumed")}</dt>
            <dd>
              {assumed.map((one) => (
                <div key={one}>{one}</div>
              ))}
            </dd>
          </>
        )}
      </dl>
      {!readOnly && (
        <footer>
          <Button type="primary" size="small" disabled={!ready} loading={save.isPending} onClick={create}>
            {t("common.create")}
          </Button>
          <Button size="small" onClick={() => router.push(handOver(given))}>
            {t("task.editDraft")}
          </Button>
          <Button size="small" type="text" onClick={onTurnDown}>
            {t("task.turnDown")}
          </Button>
        </footer>
      )}
    </section>
  );
}

export function DraftCard({ draft }: { draft: TaskDraft }) {
  const taskQ = useTaskOfDraft(draft.id);
  const [off, setOff] = useTurnedDown(draft.id);
  if (taskQ.isPending) return null;
  if (taskQ.isLoadingError) return <ErrorBox error={taskQ.error} onRetry={() => void taskQ.refetch()} />;
  if (taskQ.data) return <Created task={taskQ.data} />;
  if (!off) return <Offer draft={draft} onTurnDown={() => setOff(true)} />;
  return (
    <section className={styles.draft} data-settled aria-label={t("task.draft")}>
      <header>
        <Icon name="clock" size={16} />
        <span>{t("task.notCreated", { name: draft.name })}</span>
        <a onClick={() => setOff(false)}>{t("task.reopen")}</a>
      </header>
    </section>
  );
}
