"use client";

import { errorText } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Spin } from "antd";
import { useEffect, useState } from "react";

import { Markdown } from "@atlas/chat-ui";
import { ApiError, apiUrl, goLogin, send } from "@atlas/web-core";

import { t } from "@/i18n";
import { API_ROOT, client } from "@/lib/api";

const MARKDOWN = /\.(md|markdown)$/i;
const TEXT = /\.(txt|json|ya?ml|csv|tsv|py|ts|tsx|js|jsx|java|go|rs|sql|sh|patch|diff|html?|css|xml|toml|ini|log|env|conf|properties|kt|swift|c|h|cpp|hpp|rb|php)$/i;
const IMAGE: Record<string, string> = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", gif: "image/gif", webp: "image/webp" };
const LIMIT = 2 * 1024 * 1024;

export type FileKind = "markdown" | "text" | "image" | "pdf" | "other";

export function kindOf(path: string): FileKind {
  if (MARKDOWN.test(path)) return "markdown";
  if (TEXT.test(path)) return "text";
  const ext = path.split(".").pop()?.toLowerCase() ?? "";
  if (IMAGE[ext]) return "image";
  if (ext === "pdf") return "pdf";
  return "other";
}

const downloadPath = (processId: string) => `/processes/${processId}/space/download`;

export function downloadUrl(processId: string, path: string): string {
  return apiUrl(downloadPath(processId), { path }, API_ROOT);
}

async function fetchFile(processId: string, path: string): Promise<ArrayBuffer> {
  try {
    return await (await send(client, downloadPath(processId), { query: { path } })).arrayBuffer();
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) goLogin();
    throw e;
  }
}

export function FileViewer({ processId, path }: { processId: string; path: string }) {
  const kind = kindOf(path);
  const q = useQuery({
    queryKey: ["process", processId, "space", "file", path],
    queryFn: () => fetchFile(processId, path),
    enabled: kind !== "other",
    staleTime: 5_000,
    retry: false,
  });
  if (kind === "other") return <div className="pcard sm muted">{t("view.cantPreview")}</div>;
  if (q.isPending) return <Spin style={{ display: "block", margin: "80px auto" }} />;
  if (q.error) return <div className="pcard sm muted">{errorText(q.error)}</div>;
  const buf = q.data;
  if (kind === "image" || kind === "pdf") return <Binary buf={buf} path={path} kind={kind} />;
  const cut = buf.byteLength > LIMIT;
  const text = new TextDecoder().decode(buf.slice(0, LIMIT));
  return (
    <>
      {!text.trim() ? (
        <div className="pcard sm muted">{t("view.emptyFile")}</div>
      ) : kind === "markdown" ? (
        <Markdown className="mdoc">{text}</Markdown>
      ) : (
        <pre className="codedoc">{text}</pre>
      )}
      {cut && <div className="xs faint" style={{ marginTop: 8 }}>{t("view.partial")}</div>}
    </>
  );
}

function Binary({ buf, path, kind }: { buf: ArrayBuffer; path: string; kind: "image" | "pdf" }) {
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    const ext = path.split(".").pop()?.toLowerCase() ?? "";
    const u = URL.createObjectURL(new Blob([buf], { type: kind === "pdf" ? "application/pdf" : IMAGE[ext] }));
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [buf, path, kind]);
  if (!url) return null;
  if (kind === "pdf") return <iframe src={url} title={path} style={{ width: "100%", height: "calc(100vh - 120px)", border: "1px solid var(--line)", borderRadius: 10 }} />;
  // eslint-disable-next-line @next/next/no-img-element -- 本地 blob 地址，不走图片优化
  return <img src={url} alt={path} style={{ maxWidth: "100%", border: "1px solid var(--line)", borderRadius: 10 }} />;
}
