"use client";

import { errorText, Icon } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, App as AntdApp, Button, Dropdown, Input, Modal, Tag } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";

import { t } from "@/i18n";
import { type ThreadDevice, deviceStatusText, useDeviceChanges } from "@/api/devices";
import { qk } from "@/api/keys";
import type { Thread } from "@/api/types";
import { flattenMessages, uploadThreadFile, useDeleteThread, useMessages, useRenameThread, useThread } from "@/api/threads";
import { BASE_PATH, http } from "@/lib/http";
import { usePageVisible } from "@/lib/usePageVisible";
import { BackfillNotice } from "@/features/memory/BackfillNotice";
import { DraftCard } from "@/features/tasks/DraftCard";
import { handOver } from "@/features/tasks/handover";
import { InstructionsMessage } from "@/features/tasks/InstructionsMessage";
import { useBrowserStatus } from "@atlas/chat-ui/src/api/browser";
import { ThreadConversation, type ConversationStreamState } from "@atlas/chat-ui/src/chat/ThreadConversation";
import { useViewing } from "@atlas/chat-ui/src/chat/useViewing";
import { textOf } from "@atlas/chat-ui/src/lib/conversation";
import type { ContextUsageData } from "@atlas/chat-ui/src/lib/events";
import { randomId } from "@atlas/chat-ui/src/lib/id";

import { ContextMeter } from "./ContextMeter";
import { DeviceFilesDrawer } from "./DeviceFiles";
import { FilesDrawer, useFileCount } from "./FilesPanel";
import { appName } from "./threadState";

export function ChatWorkbench({ threadId }: { threadId: string }) {
  const router = useRouter();
  const { message, modal } = AntdApp.useApp();
  const threadQ = useThread(threadId);
  const rename = useRenameThread(threadId);
  const del = useDeleteThread();
  const [filesOpen, setFilesOpen] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);

  const [live, setLive] = useState<{ running: boolean; filesWritten: number; usage?: ContextUsageData }>({
    running: false,
    filesWritten: 0,
  });
  const onStreamState = useCallback((s: ConversationStreamState) => {
    const usage = s.state?.contextUsage;
    setLive((prev) =>
      prev.running === s.running && prev.filesWritten === s.filesWritten && prev.usage === usage
        ? prev
        : { running: s.running, filesWritten: s.filesWritten, usage },
    );
  }, []);
  useViewing(threadId, live.running, usePageVisible());
  const thread = threadQ.data;
  const device = thread?.device ?? undefined;
  useQuery({
    queryKey: qk.threads.detail(threadId),
    queryFn: () => http.get(`/v1/threads/${threadId}`),
    enabled: Boolean(device),
    refetchInterval: 15_000,
  });
  const workspaceCount = useFileCount(threadId, live.running && !device, thread?.created_at);
  const changesQ = useDeviceChanges(threadId, device?.status === "online", live.running);
  const fileCount = device ? (changesQ.data?.entries.length ?? 0) : workspaceCount;
  const archived = thread?.agent_status === "archived";
  const deviceDown = device && device.status !== "online" && device.status !== "unknown";

  const upload = useCallback((file: File) => uploadThreadFile(threadId, file), [threadId]);
  const browserQ = useBrowserStatus(threadId, !device, live.running);
  const browserRunning = browserQ.data?.running === true;

  const messagesQ = useMessages(threadId);
  const opening = messagesQ.hasNextPage ? undefined : flattenMessages(messagesQ.data?.pages).find((m) => m.role === "user");
  const task = thread?.scheduled_task;
  const schedulable = thread && !task && !thread.source_app && !thread.parent_thread_id && thread.status !== "preview" && !archived;
  const schedule = () =>
    thread &&
    router.push(
      handOver({
        id: randomId(),
        name: thread.title,
        agent_id: thread.agent_id,
        device_id: device?.id,
        instructions: opening && textOf(opening.content),
      }),
    );

  const remove = () =>
    modal.confirm({
      title: t("thread.confirmDelete"),
      content: t("thread.deleteWarning"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      cancelText: t("common.cancel"),
      onOk: () =>
        del.mutateAsync(threadId).then(
          () => router.push("/"),
          (e: Error) => {
            message.error(errorText(e, t("thread.deleteFailed")));
          },
        ),
    });

  return (
    <>
      <ThreadConversation
        key={threadId}
        threadId={threadId}
        onStreamState={onStreamState}
        onAgentClick={(id) => router.push(`/agents/${id}`)}
        uploadFile={upload}
        feedback
        regenerate
        modelPicker
        readOnly={!!thread?.source_app || Boolean((deviceDown || archived) && !live.running)}
        readOnlyHint={
          thread?.source_app
            ? t("thread.fromApp", { app: appName(thread.source_app) })
            : archived
              ? t("thread.agentArchived", { name: thread.agent_name })
              : device && deviceDownHint(device)
        }
        notice={
          <>
            <BackfillNotice linkToPage />
            {deviceDown && live.running && device.status === "offline" && (
              <Alert
                type="info"
                showIcon
                style={{ marginBottom: 8 }}
                message={t("thread.deviceLost", { name: device.name })}
                description={t("thread.deviceLostHint")}
              />
            )}
          </>
        }
        renderTaskDraft={(draft) => <DraftCard draft={draft} />}
        renderUserMessage={(one, text) => (task && one.id === opening?.id ? <InstructionsMessage text={text} /> : undefined)}
        headerExtra={(sources) => (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            {task && <TaskChip task={task} />}
            {device && <DeviceChip device={device} />}
            <ContextMeter threadId={threadId} live={live.usage} running={live.running} minPercent={60} />
            {browserRunning && (
              <Button
                size="small"
                type="text"
                icon={<Icon name="globe" size={15} />}
                href={`${BASE_PATH}/browser/${threadId}`}
                target="_blank"
                rel="noopener noreferrer"
                title={t("thread.watchBrowser")}
              >
                {t("device.browser")}
              </Button>
            )}
            <Button size="small" type="text" icon={<Icon name="folder" size={15} />} onClick={() => setFilesOpen(true)}>
              {t("common.files")}{fileCount > 0 && <span style={{ color: "var(--fg-3)" }}> {fileCount}</span>}
            </Button>
            {sources}
            <Dropdown
              trigger={["click"]}
              placement="bottomRight"
              menu={{
                items: [
                  { key: "rename", icon: <Icon name="pencil" size={14} />, label: t("common.rename") },
                  ...(schedulable ? [{ key: "schedule", icon: <Icon name="clock" size={14} />, label: t("task.fromChat") }] : []),
                  { type: "divider" },
                  { key: "delete", icon: <Icon name="trash" size={14} />, label: t("common.delete"), danger: true },
                ],
                onClick: ({ key }) => {
                  if (key === "rename") setRenaming(thread?.title ?? "");
                  if (key === "schedule") schedule();
                  if (key === "delete") remove();
                },
              }}
            >
              <Button size="small" type="text" icon={<Icon name="more" size={16} />} aria-label={t("common.more")} />
            </Dropdown>
          </span>
        )}
      />

      {device ? (
        <DeviceFilesDrawer
          threadId={threadId}
          device={device}
          running={live.running}
          open={filesOpen}
          onClose={() => setFilesOpen(false)}
        />
      ) : (
        <FilesDrawer
          threadId={threadId}
          workspaceDir={thread?.workspace_dir}
          since={thread?.created_at}
          running={live.running}
          writtenCount={live.filesWritten}
          open={filesOpen}
          onClose={() => setFilesOpen(false)}
        />
      )}

      <Modal
        open={renaming !== null}
        title={t("thread.rename")}
        okText={t("common.save")}
        cancelText={t("common.cancel")}
        confirmLoading={rename.isPending}
        onCancel={() => setRenaming(null)}
        onOk={() =>
          rename.mutate((renaming ?? "").trim() || (thread?.title ?? ""), {
            onSuccess: () => setRenaming(null),
            onError: (e) => message.error(errorText(e, t("thread.saveFailed"))),
          })
        }
      >
        <Input value={renaming ?? ""} onChange={(e) => setRenaming(e.target.value)} maxLength={200} autoFocus />
      </Modal>
    </>
  );
}

function TaskChip({ task }: { task: NonNullable<Thread["scheduled_task"]> }) {
  if (task.name === null) return <Tag style={{ marginInlineEnd: 0 }}>{t("task.deleted")}</Tag>;
  return (
    <Link href={`/tasks/${task.id}`}>
      <Tag icon={<Icon name="clock" size={12} style={{ marginInlineEnd: 4 }} />} style={{ marginInlineEnd: 0, cursor: "pointer" }}>
        {t("task.of", { name: task.name })}
      </Tag>
    </Link>
  );
}

function DeviceChip({ device }: { device: ThreadDevice }) {
  const online = device.status === "online";
  return (
    <span
      title={t("thread.runsOnDevice", { name: device.name, dir: device.project_dir, status: deviceStatusText(device.status) })}
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        height: 24,
        padding: "0 8px",
        borderRadius: 6,
        border: "1px solid var(--line)",
        fontSize: 12,
        maxWidth: 360,
        whiteSpace: "nowrap",
        minWidth: 0,
      }}
    >
      <span
        aria-hidden="true"
        style={{
          width: 7,
          height: 7,
          borderRadius: "50%",
          flex: "none",
          background: online ? "var(--success, #16a34a)" : "var(--fg-4, #b5b5c3)",
        }}
      />
      <Icon name="laptop" size={13} />
      <span style={{ flex: "none" }}>{device.name}</span>
      <span
        style={{
          fontFamily: "var(--mono)",
          color: "var(--fg-3)",
          overflow: "hidden",
          textOverflow: "ellipsis",
          whiteSpace: "nowrap",
        }}
      >
        {device.project_dir}
      </span>
    </span>
  );
}

function deviceDownHint(device: ThreadDevice): string {
  return device.status === "revoked"
    ? t("thread.deviceRevoked", { name: device.name })
    : t("thread.deviceOffline", { name: device.name });
}
