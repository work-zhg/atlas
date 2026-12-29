"use client";

import { ErrorBox, FileIcon } from "@atlas/ui";
import { Alert, Spin } from "antd";
import { type ReactNode, useEffect, useMemo, useRef } from "react";

import { t } from "@/i18n";
import { cellAt } from "@/lib/cells";
import { usePreview } from "@/lib/hooks";
import { wholeFile } from "@/lib/lines";
import { splitArticle } from "@/lib/markdown";
import { type MarkedArticle, markedArticle } from "@/lib/marked";
import { baseOf } from "@/lib/paths";
import type { FileDiff, Preview, Tree } from "@/lib/types";

import { Cells, DiffView, Rows } from "./DiffView";
import styles from "./history.module.css";
import { LinesView } from "./LinesView";
import { FilePreview } from "./preview/FilePreview";
import { MarkdownView } from "./preview/MarkdownView";
import previewStyles from "./preview/preview.module.css";
import { SheetView } from "./preview/SheetView";
import type { Quote } from "./preview/quote";
import readerStyles from "./reader.module.css";

interface ChangeViewProps {
  project: string;
  tree: Tree;
  diff: FileDiff;
  commit: string;
  parent: string | null;
  onQuote: (quote: Quote | null) => void;
}

export function Title({ file: { kind, path }, children }: { file: Pick<FileDiff, "kind" | "path">; children?: ReactNode }) {
  return (
    <h1 className={readerStyles.title}>
      {kind !== "markdown" && <FileIcon kind={kind} path={path} size={24} />}
      <span>{children ?? baseOf(path)}</span>
    </h1>
  );
}

function Whole({ page, ...props }: ChangeViewProps & { page: Preview }) {
  const { project, tree, diff, commit, onQuote } = props;
  const then = useMemo(() => ({ ...tree, commit }), [tree, commit]);
  const article = useMemo(() => splitArticle(diff.kind === "markdown" ? (page.text ?? "") : ""), [diff.kind, page.text]);
  return (
    <>
      <Title file={diff}>{article.title}</Title>
      <FilePreview project={project} tree={then} preview={page} body={article.body} onQuote={onQuote} />
    </>
  );
}

function Article({ project, tree, diff, commit, article: { was, title, pieces } }: ChangeViewProps & { article: MarkedArticle }) {
  const then = useMemo(() => ({ ...tree, commit }), [tree, commit]);
  return (
    <>
      <Title file={diff}>
        <span className={styles.marked}>
          {was !== null && was !== title && <del>{was}</del>} {was === title ? title : title !== null && <ins>{title}</ins>}
          {was === null && title === null && baseOf(diff.path)}
        </span>
      </Title>
      <div className={`${previewStyles.article} ${styles.marked}`}>
        {pieces.map((piece, n) =>
          piece.kind === "text" ? (
            <MarkdownView key={n} project={project} path={diff.path} tree={then} body={piece.source} />
          ) : (
            <div key={n} className={styles.boxed}>
              <LinesView lines={piece.lines} />
            </div>
          ),
        )}
      </div>
    </>
  );
}

function Table({ diff, page, onQuote }: ChangeViewProps & { page: Preview }) {
  const sheets = page.sheets ?? [];
  const shown = (sheet: string, row: number) => (sheets.find((s) => s.name === sheet)?.rows.length ?? 0) > row;
  const beyond = diff.cells.filter((c) => !shown(c.sheet, cellAt(c.cell).r));
  const below = diff.rows.filter((r) => r.op === "-" || !shown(r.sheet, r.row - 1));
  return (
    <>
      <Title file={diff} />
      <SheetView sheets={sheets} changes={diff} onQuote={onQuote} />
      {beyond.length + below.length > 0 && (
        <div className={`${styles.file} ${styles.below}`}>
          <div className={styles.place}>{beyond.length || below.some((r) => r.op === "+") ? t("diff.outsideTable") : t("diff.deletedRows")}</div>
          <Cells cells={beyond} />
          <Rows rows={below} />
        </div>
      )}
      {diff.truncated && <div className={styles.place}>{t("diff.partialMarks")}</div>}
    </>
  );
}

function Marked({ page, ...props }: ChangeViewProps & { page: Preview }) {
  const { diff } = props;
  const lines = useMemo(() => (page.text != null && !page.truncated && !diff.truncated && diff.hunks.length ? wholeFile(page.text, diff.hunks) : null), [page, diff]);
  const article = useMemo(() => (lines && diff.kind === "markdown" ? markedArticle(lines) : null), [lines, diff.kind]);
  if (article) return <Article {...props} article={article} />;
  if (lines)
    return (
      <>
        <Title file={diff} />
        <div className={styles.boxed}>
          <LinesView lines={lines} numbered />
        </div>
      </>
    );
  if (page.sheets && (diff.cells.length || diff.rows.length)) return <Table {...props} page={page} />;
  return (
    <>
      <div className={styles.above}>
        <DiffView diff={diff} />
      </div>
      {page.view !== "none" && <Whole {...props} page={page} />}
    </>
  );
}

export function ChangeView(props: ChangeViewProps) {
  const { project, diff, commit, parent } = props;
  const deleted = diff.change === "deleted";
  const at = deleted ? parent : commit;
  const page = usePreview(project, diff.path, at ?? undefined, at);
  const box = useRef<HTMLDivElement>(null);
  const ready = page.data !== undefined;
  useEffect(() => {
    if (ready) box.current?.querySelector(`.${styles.marked} :is(del, ins), .${styles.line}:not([data-op=" "])`)?.scrollIntoView({ block: "center" });
  }, [ready]);
  if (page.isLoadingError) return <ErrorBox error={page.error} onRetry={() => void page.refetch()} />;
  if (!page.data) return <Spin style={{ display: "block", margin: "80px auto" }} />;
  return (
    <div ref={box}>
      {deleted && <Alert type="info" showIcon style={{ marginBottom: 20 }} message={t("diff.fileDeleted")} />}
      {deleted || diff.change === "added" ? <Whole {...props} commit={at ?? commit} page={page.data} /> : <Marked {...props} page={page.data} />}
    </div>
  );
}
