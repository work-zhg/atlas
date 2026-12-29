"use client";

import { errorText, Icon } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, App as AntdApp, Button, Dropdown, Input, Modal } from "antd";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";

import { type ThreadDevice, deviceStatusText, useDeviceChanges } from "@/api/devices";
import { qk } from "@/api/keys";
import { uploadThreadFile, useDeleteThread, useRenameThread, useThread } from "@/api/threads";
import { BASE_PATH, http } from "@/lib/http";
import { usePageVisible } from "@/lib/usePageVisible";
import { BackfillNotice } from "@/features/memory/BackfillNotice";
import { useBrowserStatus } from "@atlas/chat-ui/src/api/browser";
import { ThreadConversation, type ConversationStreamState } from "@atlas/chat-ui/src/chat/ThreadConversation";
import { useViewing } from "@atlas/chat-ui/src/chat/useViewing";
import type { ContextUsageData } from "@atlas/chat-ui/src/lib/events";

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

  const remove = () =>
    modal.confirm({
      title: "删除这个对话？",
      content: "对话记录删除后不能恢复。工作目录里的文件不删，还在工作空间里。",
      okText: "删除",
      okButtonProps: { danger: true },
      cancelText: "取消",
      onOk: () =>
        del.mutateAsync(threadId).then(
          () => router.push("/"),
          (e: Error) => {
            message.error(errorText(e, "没有删除成功："));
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
            ? `这个对话来自 ${appName(thread.source_app)}，请回到 ${appName(thread.source_app)} 里继续`
            : archived
              ? `智能体「${thread.agent_name}」已归档，不能再发起新的对话，这里只能查看记录`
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
                message={`和你的电脑「${device.name}」的连接断了：这一轮还在电脑上进行，连上后接着显示`}
                description="不用做什么，电脑重新连上平台后自动接上；也可以点停止结束这一轮。"
              />
            )}
          </>
        }
        headerExtra={(sources) => (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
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
                title="在新标签看智能体操作浏览器"
              >
                浏览器
              </Button>
            )}
            <Button size="small" type="text" icon={<Icon name="folder" size={15} />} onClick={() => setFilesOpen(true)}>
              文件{fileCount > 0 && <span style={{ color: "var(--fg-3)" }}> {fileCount}</span>}
            </Button>
            {sources}
            <Dropdown
              trigger={["click"]}
              placement="bottomRight"
              menu={{
                items: [
                  { key: "rename", icon: <Icon name="pencil" size={14} />, label: "重命名" },
                  { type: "divider" },
                  { key: "delete", icon: <Icon name="trash" size={14} />, label: "删除", danger: true },
                ],
                onClick: ({ key }) => {
                  if (key === "rename") setRenaming(thread?.title ?? "");
                  if (key === "delete") remove();
                },
              }}
            >
              <Button size="small" type="text" icon={<Icon name="more" size={16} />} aria-label="更多" />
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
        title="重命名对话"
        okText="保存"
        cancelText="取消"
        confirmLoading={rename.isPending}
        onCancel={() => setRenaming(null)}
        onOk={() =>
          rename.mutate((renaming ?? "").trim() || (thread?.title ?? ""), {
            onSuccess: () => setRenaming(null),
            onError: (e) => message.error(errorText(e, "没有保存成功：")),
          })
        }
      >
        <Input value={renaming ?? ""} onChange={(e) => setRenaming(e.target.value)} maxLength={200} autoFocus />
      </Modal>
    </>
  );
}

function DeviceChip({ device }: { device: ThreadDevice }) {
  const online = device.status === "online";
  return (
    <span
      title={`跑在「${device.name}」的 ${device.project_dir}（${deviceStatusText(device.status)}；建好后不能换）`}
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
    ? `这个对话所在的电脑「${device.name}」已被吊销，只能查看对话记录`
    : `你的电脑「${device.name}」不在线：在电脑上启动连接器（atlas-connect run）后就能接着对话`;
}
