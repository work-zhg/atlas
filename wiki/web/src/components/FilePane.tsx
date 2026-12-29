"use client";

import { copyText, dateTime, errorText, ErrorBox, Icon } from "@atlas/ui";
import { App, Button, Dropdown, Spin, Tag, type MenuProps } from "antd";
import { Fragment, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { api, rawUrl } from "@/lib/api";
import { openChat, wikiRef } from "@/lib/actions";
import { useHistory, usePreview, useRefresh } from "@/lib/hooks";
import { sizeText, typeName } from "@/lib/kinds";
import { splitArticle } from "@/lib/markdown";
import { baseOf } from "@/lib/paths";
import type { Done, Project, Tree, WikiFile } from "@/lib/types";

import { FileIcon } from "./bits";
import { Author } from "./History";
import { FilePreview } from "./preview/FilePreview";
import { scrollToAnchor } from "./preview/MarkdownView";
import { type Quote, useTextQuote } from "./preview/quote";
import styles from "./reader.module.css";

export type Dialog = "upload" | "replace" | "rename" | "local" | "source" | "history" | "settings";

const PLAIN = ["markdown", "csv"];
const QUOTE_GAP_PX = 42;
const QUOTE_HALF_PX = 62;

interface Heading {
  id: string;
  text: string;
  sub: boolean;
}

function QuoteButton({ quote, onClick }: { quote: Quote; onClick: () => void }) {
  const left = Math.max(8, Math.min(quote.x - QUOTE_HALF_PX, window.innerWidth - 2 * QUOTE_HALF_PX - 8));
  const top = quote.y > 2 * QUOTE_GAP_PX ? quote.y - QUOTE_GAP_PX : quote.y + QUOTE_GAP_PX / 2;
  return (
    <button type="button" className={styles.quote} style={{ left, top }} onMouseDown={(e) => e.preventDefault()} onClick={onClick}>
      <Icon name="spark" size={14} />
      引用到对话
    </button>
  );
}

function Byline({ project, file, onHistory }: { project: string; file: WikiFile; onHistory: () => void }) {
  const last = useHistory(project, file.path).data?.pages[0]?.items[0];
  return (
    <div className={styles.byline}>
      {last && (
        <>
          <Author entry={last} />
          <a role="button" tabIndex={0} onClick={onHistory} onKeyDown={(e) => e.key === "Enter" && onHistory()}>
            {dateTime(last.at)} 更新
          </a>
        </>
      )}
      {file.kind !== "markdown" && (
        <>
          <span>{typeName(file.kind, file.path)}</span>
          <span>{sizeText(file.size)}</span>
        </>
      )}
    </div>
  );
}

interface FilePaneProps {
  project: Project;
  tree: Tree;
  file: WikiFile;
  treeButton: ReactNode;
  onOpen: (dialog: Dialog) => void;
  onDeleted: (text: string, done: Done) => void;
}

export function FilePane({ project, tree, file, treeButton, onOpen, onDeleted }: FilePaneProps) {
  const { message, modal } = App.useApp();
  const refresh = useRefresh(project.id);
  const box = useRef<HTMLDivElement>(null);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [outline, setOutline] = useState<Heading[]>([]);
  const preview = usePreview(project.id, file.path, file.blob_id, tree.commit);
  const shown = preview.data;
  const markdown = file.kind === "markdown";
  const article = useMemo(() => (markdown && shown?.text != null ? splitArticle(shown.text) : null), [markdown, shown?.text]);
  const name = baseOf(file.path);
  const editable = tree.edit.allowed;
  const pickQuote = useCallback((next: Quote | null) => setQuote(next), []);
  useTextQuote(box, pickQuote);

  useEffect(() => {
    const found = article ? [...(box.current?.querySelectorAll<HTMLElement>("h2[id], h3[id]") ?? [])] : [];
    setOutline(found.map((h) => ({ id: h.id, text: h.textContent ?? "", sub: h.tagName === "H3" })));
    const asked = decodeURIComponent(window.location.hash.slice(1));
    if (article && asked) scrollToAnchor(asked);
  }, [article]);

  const remove = () =>
    modal.confirm({
      title: `删除「${name}」？`,
      content: "其他文件中指向它的链接会一并移除。删除后可在修改记录中撤销。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          const done = await api.post(`/projects/${project.id}/files/delete`, { path: file.path, expected: file.blob_id });
          await refresh();
          onDeleted(`已删除 ${name}`, done);
        } catch (e) {
          message.error(errorText(e));
          void refresh();
        }
      },
    });
  const copyLink = async () => {
    if (await copyText(window.location.href.split("#")[0]!)) message.success("已复制");
  };

  const icon = (at: Parameters<typeof Icon>[0]["name"]) => <Icon name={at} size={14} />;
  const items: MenuProps["items"] = [
    { key: "history", icon: icon("clock"), label: "修改记录", onClick: () => onOpen("history") },
    { key: "download", icon: icon("download"), label: <a href={rawUrl(project.id, file.path, tree.commit, true)}>下载</a> },
    ...(PLAIN.includes(file.kind) ? [{ key: "source", icon: icon("text"), label: "查看源文件", onClick: () => onOpen("source") }] : []),
    { key: "link", icon: icon("link"), label: "复制链接", onClick: () => void copyLink() },
    { key: "local", icon: icon("terminal"), label: "本地编辑", onClick: () => onOpen("local") },
    ...(editable
      ? [
          { type: "divider" as const },
          { key: "replace", icon: icon("upload"), label: "上传新版本", onClick: () => onOpen("replace") },
          ...(file.path === tree.home
            ? []
            : [
                { key: "rename", icon: icon("pencil"), label: "重命名", onClick: () => onOpen("rename") },
                { key: "delete", icon: icon("trash"), label: "删除文件", danger: true, onClick: remove },
              ]),
        ]
      : []),
  ];
  const parts = [project.name, ...file.path.split("/")];
  return (
    <div className={styles.reader} data-outline={outline.length > 1 || undefined} data-wide={!markdown || undefined}>
      <article>
        <div className={styles.crumb}>
          {treeButton}
          {parts.map((part, i) => (
            <Fragment key={i}>
              {i > 0 && <Icon name="right" size={12} />}
              <span className={`wk-cut ${i === parts.length - 1 ? styles.last : ""}`}>{part}</span>
            </Fragment>
          ))}
          {project.archived && <Tag>已归档</Tag>}
          <span className={styles.crumbActions}>
            {!project.archived && (
              <Button type={editable ? "primary" : "default"} icon={<Icon name="spark" size={14} />} onClick={() => openChat([wikiRef(project, file.path)])}>
                {editable ? "在对话中修改" : "在对话中提问"}
              </Button>
            )}
            {!markdown && <Button type="text" icon={<Icon name="download" size={15} />} href={rawUrl(project.id, file.path, tree.commit, true)} aria-label="下载" title="下载" />}
            <Dropdown trigger={["click"]} placement="bottomRight" menu={{ items }}>
              <Button type="text" icon={<Icon name="more" />} aria-label="更多操作" />
            </Dropdown>
          </span>
        </div>
        <h1 className={styles.title}>
          {!markdown && <FileIcon kind={file.kind} path={file.path} size={24} />}
          {article?.title ?? name}
        </h1>
        <Byline project={project.id} file={file} onHistory={() => onOpen("history")} />
        <div ref={box}>
          {preview.isLoadingError ? (
            <ErrorBox error={preview.error} onRetry={() => void preview.refetch()} />
          ) : !shown ? (
            <Spin style={{ display: "block", margin: "80px auto" }} />
          ) : (
            <FilePreview project={project.id} tree={tree} preview={shown} body={article?.body ?? ""} onQuote={pickQuote} />
          )}
        </div>
      </article>
      {outline.length > 1 && (
        <aside className={styles.outline}>
          <h4>本文件目录</h4>
          {outline.map((h) => (
            <button key={h.id} type="button" data-sub={h.sub || undefined} onClick={() => scrollToAnchor(h.id)}>
              {h.text}
            </button>
          ))}
        </aside>
      )}
      {quote && !project.archived && <QuoteButton quote={quote} onClick={() => openChat([wikiRef(project, file.path, quote.text)])} />}
    </div>
  );
}
