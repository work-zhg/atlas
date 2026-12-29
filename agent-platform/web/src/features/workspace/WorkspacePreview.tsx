"use client";

import { errorText, Icon } from "@atlas/ui";
import { App as AntdApp, Alert, Button, Segmented, Tooltip } from "antd";
import { useEffect, useRef, useState } from "react";

import { t } from "@/i18n";
import { PreviewFetchError, previewFileUrl } from "@/api/threads";
import { downloadWorkspaceFile, useWorkspacePreview, type WorkspaceFile } from "@/api/workspace";
import { formatBytes } from "@/features/files/format";
import { extOf, IMAGE_MAX_BYTES, previewKind } from "@/features/files/previewKind";
import {
  HtmlFrame,
  ImageView,
  Loading,
  MarkdownView,
  Message,
  PdfFrame,
  TextView,
  usePreviewText,
} from "@/features/files/renderers";
import { relativeTime } from "@/lib/format";

import styles from "./workspace.module.css";

type View = "preview" | "source";

export function WorkspacePreview({
  file,
  onStep,
  canPrev,
  canNext,
  onClose,
}: {
  file: WorkspaceFile;
  onStep: (d: -1 | 1) => void;
  canPrev: boolean;
  canNext: boolean;
  onClose: () => void;
}) {
  const { message } = AntdApp.useApp();
  const session = useWorkspacePreview(true);
  const [view, setView] = useState<View>("preview");
  useEffect(() => setView("preview"), [file.path]);

  const kind = previewKind(file.path, file.size);
  const url = session.data ? previewFileUrl(session.data.base_url, file.path) : undefined;
  const needsText =
    kind === "markdown" || kind === "text" || kind === "unknown" || (kind === "html" && view === "source");
  const textQ = usePreviewText(needsText ? url : undefined, file.etag);

  const renewed = useRef(false);
  useEffect(() => {
    if (textQ.error instanceof PreviewFetchError && textQ.error.status === 410 && !renewed.current) {
      renewed.current = true;
      void session.refetch();
    }
  }, [textQ.error, session]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, textarea, .ant-modal")) return;
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowDown" && canNext) {
        e.preventDefault();
        onStep(1);
      }
      if (e.key === "ArrowUp" && canPrev) {
        e.preventDefault();
        onStep(-1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, onStep, canPrev, canNext]);

  const download = () =>
    downloadWorkspaceFile(file.path).catch((e: Error) => message.error(errorText(e)));
  const downloadButton = (
    <Button icon={<Icon name="download" size={14} />} onClick={() => void download()}>
      {t("common.download")}
    </Button>
  );
  const dir = file.path.includes("/") ? file.path.slice(0, file.path.lastIndexOf("/")) : "";

  const body = (() => {
    if (session.error) return <Message text={errorText(session.error, t("file.previewFailed"))} />;
    if (!url) return <Loading />;
    switch (kind) {
      case "empty":
        return <Message text={t("file.empty")} />;
      case "pdf":
        return <PdfFrame url={url} title={file.path} />;
      case "image":
        if (file.size > IMAGE_MAX_BYTES) {
          return <Message text={t("file.imageTooLarge", { size: formatBytes(file.size) })}>{downloadButton}</Message>;
        }
        return <ImageView key={file.etag} url={`${url}?v=${file.etag ?? ""}`} alt={file.path} />;
      case "html":
        if (view === "preview") return <HtmlFrame url={url} title={file.path} />;
        break;
    }
    if (!needsText) return <Message text={t("preview.unsupported")}>{downloadButton}</Message>;
    if (textQ.isPending) return <Loading />;
    if (textQ.error) {
      return (
        <div style={{ padding: "var(--s-5)" }}>
          <Alert type="error" showIcon message={t("file.readFailed")} description={errorText(textQ.error)} />
        </div>
      );
    }
    const data = textQ.data;
    if (data.binary) return <Message text={t("preview.unsupported")}>{downloadButton}</Message>;
    if (kind === "markdown" && view === "preview") return <MarkdownView data={data} />;
    return <TextView data={data} wrap={false} formatJson={extOf(file.path) === "json"} />;
  })();

  return (
    <aside className={styles.pv} aria-label={t("preview.title")}>
      <div className={styles.pvHead}>
        <Icon name="file" size={16} style={{ color: "var(--fg-3)", flex: "none" }} />
        <div className={styles.pvName}>
          <div className={styles.t} title={file.path}>
            {file.name}
          </div>
          <div className={styles.m}>
            {formatBytes(file.size)} · {relativeTime(file.modified_at)}
            {dir && ` · ${dir}/`}
          </div>
        </div>
        {(kind === "html" || kind === "markdown") && (
          <Segmented<View>
            size="small"
            value={view}
            onChange={setView}
            options={[
              { label: t("common.preview"), value: "preview" },
              { label: t("file.source"), value: "source" },
            ]}
          />
        )}
        <Tooltip title={t("preview.previous")}>
          <Button type="text" disabled={!canPrev} icon={<Icon name="up" size={14} />} onClick={() => onStep(-1)} />
        </Tooltip>
        <Tooltip title={t("preview.next")}>
          <Button type="text" disabled={!canNext} icon={<Icon name="down" size={14} />} onClick={() => onStep(1)} />
        </Tooltip>
        {url && (
          <Tooltip title={t("preview.openInTab")}>
            <Button
              type="text"
              icon={<Icon name="globe" size={14} />}
              href={url}
              target="_blank"
              rel="noopener noreferrer"
            />
          </Tooltip>
        )}
        <Tooltip title={t("common.download")}>
          <Button type="text" icon={<Icon name="download" size={14} />} onClick={() => void download()} />
        </Tooltip>
        <Tooltip title={t("preview.close")}>
          <Button type="text" icon={<Icon name="x" size={14} />} onClick={onClose} />
        </Tooltip>
      </div>
      <div className={styles.pvBody}>{body}</div>
    </aside>
  );
}
