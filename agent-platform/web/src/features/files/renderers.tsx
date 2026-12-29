"use client";

import { Alert, Empty, Skeleton } from "antd";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import { fetchPreviewText, PreviewFetchError, type PreviewText } from "@/api/threads";
import { Markdown } from "@/components/Markdown";
import chatStyles from "@atlas/chat-ui/src/chat/chat.module.css";
import { formatBytes } from "./format";
import { TEXT_MAX_BYTES } from "./previewKind";
import styles from "./files.module.css";

const SANDBOX = "allow-scripts allow-forms allow-modals allow-popups allow-downloads";

export function HtmlFrame({ url, title }: { url: string; title: string }) {
  return (
    <iframe
      className={styles.frame}
      src={url}
      title={title}
      sandbox={SANDBOX}
      referrerPolicy="no-referrer"
    />
  );
}

export function PdfFrame({ url, title }: { url: string; title: string }) {
  return <iframe className={styles.frame} src={url} title={title} referrerPolicy="no-referrer" />;
}

export function ImageView({ url, alt }: { url: string; alt: string }) {
  const [actual, setActual] = useState(false);
  return (
    <div className={styles.imageStage}>
      {/* eslint-disable-next-line @next/next/no-img-element -- 工作区文件，不经 next/image 优化 */}
      <img
        src={url}
        alt={alt}
        referrerPolicy="no-referrer"
        className={`${styles.image} ${actual ? styles.actual : ""}`}
        onClick={() => setActual((v) => !v)}
        title={actual ? t("file.fitWidth") : t("file.originalSize")}
      />
    </div>
  );
}

export function usePreviewText(url: string | undefined, etag: string | null | undefined) {
  return useQuery({
    queryKey: ["preview", "text", url ?? "", etag ?? ""],
    queryFn: () => fetchPreviewText(url!, TEXT_MAX_BYTES),
    enabled: Boolean(url),
    staleTime: Infinity,
    retry: (count, err) => !(err instanceof PreviewFetchError) && count < 2,
  });
}

function TruncatedNote({ data }: { data: PreviewText }) {
  if (!data.truncated) return null;
  return (
    <Alert
      type="warning"
      showIcon
      banner
      message={t("file.partial", { limit: formatBytes(TEXT_MAX_BYTES), total: formatBytes(data.total) })}
    />
  );
}

export function TextView({
  data,
  wrap,
  formatJson,
}: {
  data: PreviewText;
  wrap: boolean;
  formatJson: boolean;
}) {
  const text = useMemo(() => {
    if (!formatJson || data.truncated) return data.text;
    try {
      return JSON.stringify(JSON.parse(data.text), null, 2);
    } catch {
      return data.text;
    }
  }, [data, formatJson]);
  const gutter = useMemo(() => {
    if (wrap) return "";
    const n = text.split("\n").length;
    return Array.from({ length: n }, (_, i) => i + 1).join("\n");
  }, [text, wrap]);
  return (
    <>
      <TruncatedNote data={data} />
      <div className={styles.code}>
        {!wrap && <pre className={styles.gutter}>{gutter}</pre>}
        <pre className={`${styles.lines} ${wrap ? styles.wrap : ""}`}>{text}</pre>
      </div>
    </>
  );
}

export function MarkdownView({ data }: { data: PreviewText }) {
  return (
    <>
      <TruncatedNote data={data} />
      <div className={styles.markdown}>
        <Markdown className={chatStyles.prose}>{data.text}</Markdown>
      </div>
    </>
  );
}

export function Loading() {
  return (
    <div style={{ padding: "var(--s-6)" }}>
      <Skeleton active paragraph={{ rows: 8 }} />
    </div>
  );
}

export function Message({ text, children }: { text: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className={styles.center}>
      <Empty description={text} image={Empty.PRESENTED_IMAGE_SIMPLE}>
        {children}
      </Empty>
    </div>
  );
}
