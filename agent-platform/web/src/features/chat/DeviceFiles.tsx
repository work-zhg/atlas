"use client";

import { errorText, Icon } from "@atlas/ui";
import { App as AntdApp, Button, Drawer, Empty, Segmented, Skeleton, Tag } from "antd";
import { type ReactNode, useEffect, useState } from "react";

import { t } from "@/i18n";
import { type ThreadDevice, useDeviceChanges, useDeviceDir } from "@/api/devices";
import { downloadThreadFile } from "@/api/threads";
import { compactNumber, relativeTime } from "@/lib/format";
import { BASE_PATH } from "@/lib/http";
import styles from "@atlas/chat-ui/src/chat/chat.module.css";

type Tab = "changes" | "all";

const STATUS: Record<string, [string, string]> = {
  A: [t("change.added"), "green"],
  M: [t("change.modified"), "blue"],
  D: [t("common.delete"), "red"],
  R: [t("change.renamed"), "purple"],
};

const STEP = 19;
const indent = (depth: number) => 7 + depth * STEP;
const join = (dir: string, name: string) => (dir ? `${dir}/${name}` : name);
const fromEpoch = (s: number | null) => (s ? new Date(s * 1000).toISOString() : null);

export function DeviceFilesDrawer({
  threadId,
  device,
  running,
  open,
  onClose,
}: {
  threadId: string;
  device: ThreadDevice;
  running: boolean;
  open: boolean;
  onClose: () => void;
}) {
  const { message } = AntdApp.useApp();
  const changesQ = useDeviceChanges(threadId, true, running);
  const isRepo = changesQ.data?.is_repo ?? false;
  const [tab, setTab] = useState<Tab>("changes");
  useEffect(() => {
    if (changesQ.isSuccess && !isRepo) setTab("all");
  }, [changesQ.isSuccess, isRepo]);
  const [busy, setBusy] = useState<string>();
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(() => new Set());
  const toggle = (path: string) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      if (!next.delete(path)) next.add(path);
      return next;
    });

  const download = async (path: string) => {
    setBusy(path);
    try {
      await downloadThreadFile(threadId, path);
    } catch (err) {
      message.error(errorText(err));
    } finally {
      setBusy(undefined);
    }
  };

  const fileRow = (path: string, label: ReactNode, meta: ReactNode, depth: number, canOpen = true) => (
    <div key={path} className={styles.fileRow} style={{ paddingLeft: indent(depth) + STEP }} title={path}>
      <Icon name="file" size={14} style={{ color: "var(--fg-3)", flex: "none" }} />
      {canOpen ? (
        <a
          className={`${styles.fileName} ${styles.fileLink}`}
          href={`${BASE_PATH}/files/${threadId}?path=${encodeURIComponent(path)}`}
          target="_blank"
          rel="noopener noreferrer"
          title={t("files.previewInTab", { path })}
        >
          {label}
        </a>
      ) : (
        <span className={styles.fileName} style={{ textDecoration: "line-through", color: "var(--fg-3)" }}>
          {label}
        </span>
      )}
      <span className={styles.fileSize}>{meta}</span>
      {canOpen && (
        <Button
          size="small"
          type="text"
          aria-label={t("files.download", { path })}
          loading={busy === path}
          icon={<Icon name="download" size={13} />}
          onClick={() => void download(path)}
        />
      )}
    </div>
  );

  const offline = device.status === "offline" || changesQ.error;

  return (
    <Drawer
      open={open}
      onClose={onClose}
      width={460}
      title={t("common.files")}
      extra={
        <Button
          size="small"
          type="text"
          aria-label={t("common.refresh")}
          loading={changesQ.isFetching}
          icon={<Icon name="refresh" size={14} />}
          onClick={() => void changesQ.refetch()}
        />
      }
      footer={
        <span style={{ fontSize: 12, color: "var(--fg-3)" }}>
          <Icon name="laptop" size={13} style={{ verticalAlign: -2 }} /> {device.name}{" "}
          <span style={{ fontFamily: "var(--mono)" }}>{device.project_dir}</span>
          {t("files.onDeviceNote")}
        </span>
      }
    >
      {offline ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={
            changesQ.error
              ? errorText(changesQ.error)
              : t("files.deviceOffline", { name: device.name })
          }
        />
      ) : (
        <>
          {isRepo && (
            <Segmented<Tab>
              block
              style={{ marginBottom: 12 }}
              value={tab}
              onChange={setTab}
              options={[
                { value: "changes", label: t("files.changes", { count: changesQ.data ? ` ${changesQ.data.entries.length}` : "" }) },
                { value: "all", label: t("common.all") },
              ]}
            />
          )}
          {changesQ.isPending && <Skeleton active paragraph={{ rows: 4 }} />}
          {tab === "changes" && changesQ.data && (
            <>
              <p style={{ fontSize: 12, color: "var(--fg-3)", margin: "0 0 8px" }}>
                {t("files.changesNote")}
              </p>
              {changesQ.data.entries.length === 0 ? (
                <Empty description={t("files.noChanges")} image={Empty.PRESENTED_IMAGE_SIMPLE} />
              ) : (
                changesQ.data.entries.map((e) => {
                  const [label, color] = STATUS[e.status] ?? [e.status, "default"];
                  return fileRow(
                    e.path,
                    e.path,
                    <>
                      <Tag color={color} style={{ marginInlineEnd: 4 }}>
                        {label}
                      </Tag>
                      {e.size !== undefined && `${compactNumber(e.size)}B`}
                    </>,
                    -1,
                    e.status !== "D",
                  );
                })
              )}
            </>
          )}
          {tab === "all" && (
            <DirLevel
              threadId={threadId}
              dir=""
              depth={0}
              expanded={expanded}
              onToggle={toggle}
              renderFile={(path, name, meta, depth) => fileRow(path, name, meta, depth)}
            />
          )}
        </>
      )}
    </Drawer>
  );
}

function DirLevel({
  threadId,
  dir,
  depth,
  expanded,
  onToggle,
  renderFile,
}: {
  threadId: string;
  dir: string;
  depth: number;
  expanded: ReadonlySet<string>;
  onToggle: (path: string) => void;
  renderFile: (path: string, name: string, meta: ReactNode, depth: number) => ReactNode;
}) {
  const dirQ = useDeviceDir(threadId, dir, true);
  if (dirQ.isPending) return <Skeleton active title={false} paragraph={{ rows: 2 }} style={{ paddingLeft: indent(depth) }} />;
  if (dirQ.error)
    return <p style={{ color: "var(--danger)", fontSize: 12.5, paddingLeft: indent(depth) }}>{errorText(dirQ.error)}</p>;
  const entries = dirQ.data.entries;
  if (depth === 0 && entries.length === 0)
    return <Empty description={t("files.projectEmpty")} image={Empty.PRESENTED_IMAGE_SIMPLE} />;
  return (
    <>
      {entries.map((e) => {
        const path = join(dir, e.name);
        if (!e.is_dir)
          return renderFile(path, e.name, `${compactNumber(e.size ?? 0)}B · ${relativeTime(fromEpoch(e.modified_at))}`, depth);
        const open = expanded.has(path);
        return (
          <div key={path}>
            <button
              type="button"
              className={styles.fileRow}
              style={{
                paddingLeft: indent(depth),
                minHeight: 34,
                border: 0,
                background: "none",
                color: "inherit",
                fontFamily: "inherit",
                cursor: "pointer",
                width: "100%",
              }}
              aria-expanded={open}
              title={path}
              onClick={() => onToggle(path)}
            >
              <Icon name={open ? "down" : "right"} size={12} style={{ color: "var(--fg-3)", flex: "none" }} />
              <Icon name="folder" size={14} style={{ color: "var(--fg-3)", flex: "none" }} />
              <span className={styles.fileName}>{e.name}</span>
            </button>
            {open && (
              <DirLevel
                threadId={threadId}
                dir={path}
                depth={depth + 1}
                expanded={expanded}
                onToggle={onToggle}
                renderFile={renderFile}
              />
            )}
          </div>
        );
      })}
      {dirQ.data.truncated && (
        <p style={{ fontSize: 12, color: "var(--fg-3)", paddingLeft: indent(depth) + STEP }}>
          {t("files.levelTruncated")}
        </p>
      )}
    </>
  );
}
