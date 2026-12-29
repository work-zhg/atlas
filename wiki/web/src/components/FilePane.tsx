"use client";

import { copyText, dateTime, errorText, ErrorBox, fileTypeName, Icon } from "@atlas/ui";
import { App, Button, Dropdown, Spin, Tag, type MenuProps } from "antd";
import { Fragment, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { t } from "@/i18n";
import { api, rawUrl } from "@/lib/api";
import { wikiRef } from "@/lib/actions";
import { useCite } from "@/lib/chat";
import { clearCited, showCited } from "@/lib/cite";
import { useHistory, usePreview, useRefresh } from "@/lib/hooks";
import { splitArticle } from "@/lib/markdown";
import { baseOf } from "@/lib/paths";
import { sizeText } from "@/lib/size";
import type { Diff, Done, Project, Tree, WikiFile } from "@/lib/types";

import { ChangeBar, type ReadingMode } from "./ChangeBar";
import { ChangeView, Title } from "./ChangeView";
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
      {t("file.quote")}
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
            {t("file.updated", { time: dateTime(last.at) })}
          </a>
        </>
      )}
      {file.kind !== "markdown" && (
        <>
          <span>{fileTypeName(file.kind, file.path)}</span>
          <span>{sizeText(file.size)}</span>
        </>
      )}
    </div>
  );
}

interface FilePaneProps {
  project: Project;
  tree: Tree;
  path: string;
  file?: WikiFile;
  change?: Diff;
  cited?: string;
  treeButton: ReactNode;
  onOpen: (dialog: Dialog) => void;
  onDeleted: (text: string, done: Done) => void;
}

export function FilePane({ project, tree, path, file, change, cited, treeButton, onOpen, onDeleted }: FilePaneProps) {
  const { message, modal } = App.useApp();
  const refresh = useRefresh(project.id);
  const { hosted, cite } = useCite();
  const changed = change?.files.find((f) => f.path === path);
  const [picked, setPicked] = useState<ReadingMode>("change");
  const mode = changed && (picked === "change" || !file) ? "change" : "page";
  const box = useRef<HTMLDivElement>(null);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [outline, setOutline] = useState<Heading[]>([]);
  const preview = usePreview(project.id, path, mode === "page" ? file?.blob_id : undefined, tree.commit);
  const shown = mode === "page" ? preview.data : undefined;
  const markdown = (file ?? changed)?.kind === "markdown";
  const article = useMemo(() => (markdown && shown?.text != null ? splitArticle(shown.text) : null), [markdown, shown?.text]);
  const name = baseOf(path);
  const editable = tree.edit.allowed;
  const pickQuote = useCallback((next: Quote | null) => setQuote(next), []);
  useTextQuote(box, pickQuote);

  useEffect(() => {
    const found = article ? [...(box.current?.querySelectorAll<HTMLElement>("h2[id], h3[id]") ?? [])] : [];
    setOutline(found.map((h) => ({ id: h.id, text: h.textContent ?? "", sub: h.tagName === "H3" })));
    const asked = decodeURIComponent(window.location.hash.slice(1));
    if (article && asked) scrollToAnchor(asked);
  }, [article]);
  useEffect(() => {
    if (cited && shown?.view === "text" && box.current) showCited(box.current, cited);
    return clearCited;
  }, [cited, shown?.view, shown?.text]);

  const remove = (gone: WikiFile) =>
    modal.confirm({
      title: t("common.confirmDelete", { name }),
      content: t("file.deleteEffect"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          const done = await api.post(`/projects/${project.id}/files/delete`, { path, expected: gone.blob_id });
          await refresh();
          onDeleted(t("file.deletedNamed", { name }), done);
        } catch (e) {
          message.error(errorText(e));
          void refresh();
        }
      },
    });
  const copyLink = async () => {
    if (await copyText(window.location.href.split("#")[0]!)) message.success(t("common.copied"));
  };

  const icon = (at: Parameters<typeof Icon>[0]["name"]) => <Icon name={at} size={14} />;
  const menuOf = (at: WikiFile): MenuProps["items"] => [
    { key: "history", icon: icon("clock"), label: t("history.title"), onClick: () => onOpen("history") },
    { key: "download", icon: icon("download"), label: <a href={rawUrl(project.id, path, tree.commit, true)}>{t("common.download")}</a> },
    ...(PLAIN.includes(at.kind) ? [{ key: "source", icon: icon("text"), label: t("file.source"), onClick: () => onOpen("source") }] : []),
    { key: "link", icon: icon("link"), label: t("file.copyLink"), onClick: () => void copyLink() },
    { key: "local", icon: icon("terminal"), label: t("file.editLocally"), onClick: () => onOpen("local") },
    ...(editable
      ? [
          { type: "divider" as const },
          { key: "replace", icon: icon("upload"), label: t("file.uploadVersion"), onClick: () => onOpen("replace") },
          ...(path === tree.home
            ? []
            : [
                { key: "rename", icon: icon("pencil"), label: t("common.rename"), onClick: () => onOpen("rename") },
                { key: "delete", icon: icon("trash"), label: t("file.delete"), danger: true, onClick: () => remove(at) },
              ]),
        ]
      : []),
  ];
  const parts = [project.name, ...path.split("/")];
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
          {project.archived && <Tag>{t("project.archived")}</Tag>}
          <span className={styles.crumbActions}>
            {file && !project.archived && (
              <Button type={editable ? "primary" : "default"} icon={<Icon name="spark" size={14} />} onClick={() => void cite(wikiRef(project, path))}>
                {hosted ? t("file.quote") : editable ? t("file.editInChat") : t("file.askInChat")}
              </Button>
            )}
            {file && !markdown && <Button type="text" icon={<Icon name="download" size={15} />} href={rawUrl(project.id, path, tree.commit, true)} aria-label={t("common.download")} title={t("common.download")} />}
            {file && (
              <Dropdown trigger={["click"]} placement="bottomRight" menu={{ items: menuOf(file) }}>
                <Button type="text" icon={<Icon name="more" />} aria-label={t("file.more")} />
              </Dropdown>
            )}
          </span>
        </div>
        {change && changed && <ChangeBar project={project.id} diff={change} path={path} mode={mode} onMode={file && setPicked} editable={editable} />}
        {mode === "page" && file && <Title file={file}>{article?.title}</Title>}
        {!changed && file && <Byline project={project.id} file={file} onHistory={() => onOpen("history")} />}
        <div ref={box}>
          {mode === "change" && change && changed ? (
            <ChangeView project={project.id} tree={tree} diff={changed} commit={change.commit.commit} parent={change.parent} onQuote={pickQuote} />
          ) : preview.isLoadingError ? (
            <ErrorBox error={preview.error} onRetry={() => void preview.refetch()} />
          ) : !shown ? (
            <Spin style={{ display: "block", margin: "80px auto" }} />
          ) : (
            <FilePreview project={project.id} tree={tree} preview={shown} body={article?.body ?? ""} cited={cited} onQuote={pickQuote} />
          )}
        </div>
      </article>
      {outline.length > 1 && (
        <aside className={styles.outline}>
          <h4>{t("file.outline")}</h4>
          {outline.map((h) => (
            <button key={h.id} type="button" data-sub={h.sub || undefined} onClick={() => scrollToAnchor(h.id)}>
              {h.text}
            </button>
          ))}
        </aside>
      )}
      {quote && file && !project.archived && <QuoteButton quote={quote} onClick={() => void cite(wikiRef(project, path, quote.text)).then(() => setQuote(null))} />}
    </div>
  );
}
