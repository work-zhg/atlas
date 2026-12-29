"use client";

import { errorText, Icon, Rich } from "@atlas/ui";
import { App as AntdApp, Alert, Button, Segmented, Switch, Tag, Tooltip } from "antd";
import { useCallback, useEffect, useRef, useState } from "react";

import { t } from "@/i18n";
import { useDeviceDir } from "@/api/devices";
import {
  downloadThreadFile,
  PreviewFetchError,
  previewFileUrl,
  usePreviewSession,
  useThread,
  useThreadFiles,
} from "@/api/threads";
import { relativeTime } from "@/lib/format";
import { formatBytes } from "./format";
import { extOf, IMAGE_MAX_BYTES, previewKind } from "./previewKind";
import {
  HtmlFrame,
  ImageView,
  Loading,
  MarkdownView,
  Message,
  PdfFrame,
  TextView,
  usePreviewText,
} from "./renderers";
import styles from "./files.module.css";

type View = "preview" | "source";

export function FilePreviewPage({ threadId, path }: { threadId: string; path: string }) {
  const { message } = AntdApp.useApp();
  const threadQ = useThread(threadId);
  const device = threadQ.data?.device ?? undefined;
  const slash = path.lastIndexOf("/");
  const dir = slash >= 0 ? path.slice(0, slash + 1) : "";
  const name = path.slice(slash + 1);
  const filesQ = useThreadFiles(threadQ.isSuccess && !device ? threadId : undefined, true);
  const dirQ = useDeviceDir(threadId, dir.replace(/\/$/, ""), Boolean(device));
  const session = usePreviewSession(threadId);

  const files = filesQ.data?.data ?? [];
  const local = dirQ.data?.entries.find((e) => e.name === name && !e.is_dir);
  const entry = device
    ? local && {
        path,
        size: local.size ?? 0,
        modified_at: new Date((local.modified_at ?? 0) * 1000).toISOString(),
        etag: local.version,
      }
    : files.find((f) => f.path === path);
  const listing = device ? dirQ : filesQ;
  const kind = previewKind(path, entry?.size);
  const url = session.data ? previewFileUrl(session.data.base_url, path) : undefined;

  const [view, setView] = useState<View>("preview");
  const [wrap, setWrap] = useState(false);
  const [formatJson, setFormatJson] = useState(true);
  const [frameKey, setFrameKey] = useState(0);
  const [downloading, setDownloading] = useState(false);

  const siteSig = device
    ? (dirQ.data?.entries ?? []).map((e) => `${e.name}:${e.version ?? ""}`).join("|")
    : files.map((f) => `${f.path}:${f.etag ?? ""}`).join("|");
  const [loadedSig, setLoadedSig] = useState<string>();
  useEffect(() => {
    if (loadedSig === undefined && listing.isSuccess) setLoadedSig(siteSig);
  }, [loadedSig, listing.isSuccess, siteSig]);
  const siteChanged = kind === "html" && view === "preview" && loadedSig !== undefined && siteSig !== loadedSig;

  const needsText =
    kind === "markdown" || kind === "text" || kind === "unknown" || (kind === "html" && view === "source");
  const textQ = usePreviewText(needsText ? url : undefined, entry?.etag);

  const renewed = useRef(false);
  useEffect(() => {
    if (textQ.error instanceof PreviewFetchError && textQ.error.status === 410 && !renewed.current) {
      renewed.current = true;
      void session.refetch();
    }
  }, [textQ.error, session]);

  useEffect(() => {
    document.title = t("file.previewTitle", { name: name || t("common.file") });
  }, [name]);

  const reload = useCallback(async () => {
    renewed.current = false;
    await session.refetch();
    setFrameKey((k) => k + 1);
    setLoadedSig(siteSig);
    void listing.refetch();
  }, [session, siteSig, listing]);

  const download = async () => {
    setDownloading(true);
    try {
      await downloadThreadFile(threadId, path);
    } catch (err) {
      message.error(errorText(err));
    } finally {
      setDownloading(false);
    }
  };

  const hasSource = kind === "html" || kind === "markdown";
  const showsText = needsText && !(kind === "markdown" && view === "preview");
  const isJson = extOf(path) === "json";
  const downloadButton = (
    <Button icon={<Icon name="download" size={14} />} loading={downloading} onClick={() => void download()}>
      {t("common.download")}
    </Button>
  );

  const body = (() => {
    if (!path) return <Message text={t("file.pathMissing")} />;
    if (session.error) {
      return <Message text={errorText(session.error, t("file.previewFailed"))} />;
    }
    if (threadQ.isPending) return <Loading />;
    if (device && dirQ.error) return <Message text={errorText(dirQ.error)} />;
    if (!device && filesQ.data && !filesQ.data.configured) {
      return <Message text={t("file.noStorage")} />;
    }
    if (listing.isSuccess && !listing.data.truncated && !entry) {
      return <Message text={t("file.gone")} />;
    }
    if (!url || (!entry && listing.isPending)) return <Loading />;

    switch (kind) {
      case "empty":
        return <Message text={t("file.empty")} />;
      case "pdf":
        return <PdfFrame url={url} title={path} />;
      case "image":
        if ((entry?.size ?? 0) > IMAGE_MAX_BYTES) {
          return <Message text={t("file.imageTooLarge", { size: formatBytes(entry!.size) })}>{downloadButton}</Message>;
        }
        return <ImageView key={entry?.etag} url={`${url}?v=${entry?.etag ?? ""}`} alt={path} />;
      case "html":
        if (view === "preview") return <HtmlFrame key={frameKey} url={url} title={path} />;
        break;
    }

    if (textQ.isPending) return <Loading />;
    if (textQ.error) {
      return (
        <div style={{ padding: "var(--s-5)" }}>
          <Alert type="error" showIcon message={t("file.readFailed")} description={errorText(textQ.error)} />
        </div>
      );
    }
    const data = textQ.data;
    if (data.binary) return <Message text={t("file.binary")}>{downloadButton}</Message>;
    if (kind === "markdown" && view === "preview") return <MarkdownView data={data} />;
    return <TextView data={data} wrap={wrap} formatJson={isJson && formatJson} />;
  })();

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <Icon name="file" size={16} style={{ color: "var(--fg-3)", flex: "none" }} />
        <span className={styles.path} title={path}>
          {dir && <span className={styles.dir}>{dir}</span>}
          {name}
        </span>
        {entry && (
          <span className={styles.meta} title={entry.modified_at ?? undefined}>
            {formatBytes(entry.size)} · {relativeTime(entry.modified_at)}
          </span>
        )}
        {device && (
          <Tag title={t("file.projectOn", { name: device.name, directory: device.project_dir })} style={{ marginInlineEnd: 0 }}>
            <Icon name="laptop" size={12} style={{ verticalAlign: -2 }} /> {t("file.onComputer", { name: device.name })}
          </Tag>
        )}

        <div className={styles.actions}>
          {hasSource && (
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
          {showsText && (
            <span className={styles.meta} style={{ display: "flex", alignItems: "center", gap: 6 }}>
              {t("file.wrap")} <Switch size="small" checked={wrap} onChange={setWrap} />
            </span>
          )}
          {showsText && isJson && (
            <span className={styles.meta} style={{ display: "flex", alignItems: "center", gap: 6 }}>
              {t("file.format")} <Switch size="small" checked={formatJson} onChange={setFormatJson} />
            </span>
          )}
          <Tooltip title={t("file.reload")}>
            <Button
              type="text"
              aria-label={t("file.reload")}
              icon={<Icon name="retry" size={14} />}
              loading={session.isFetching}
              onClick={() => void reload()}
            />
          </Tooltip>
          {url && (
            <Tooltip title={t("file.openRawHint")}>
              <Button
                type="text"
                aria-label={t("file.openRaw")}
                icon={<Icon name="globe" size={14} />}
                href={url}
                target="_blank"
                rel="noopener noreferrer"
              />
            </Tooltip>
          )}
          {downloadButton}
        </div>
      </header>

      {siteChanged && (
        <div className={styles.banner}>
          <Icon name="warn" size={14} />
          <Rich>{t.rich("file.updated", { a: (said) => <Button size="small" onClick={() => void reload()}>{said}</Button> })}</Rich>
        </div>
      )}

      <div className={styles.body}>{body}</div>
    </div>
  );
}
