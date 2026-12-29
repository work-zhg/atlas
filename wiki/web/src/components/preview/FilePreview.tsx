"use client";

import { EmptyState, Icon } from "@atlas/ui";
import { Alert, Button, Spin } from "antd";
import { memo } from "react";

import { t } from "@/i18n";
import { rawUrl } from "@/lib/api";
import { baseOf } from "@/lib/paths";
import type { Preview, Tree } from "@/lib/types";

import { CodeView } from "./CodeView";
import { MarkdownView } from "./MarkdownView";
import { PdfView } from "./PdfView";
import styles from "./preview.module.css";
import type { Quote } from "./quote";
import { SheetView } from "./SheetView";

interface FilePreviewProps {
  project: string;
  tree: Tree;
  preview: Preview;
  body: string;
  cited?: string;
  onQuote: (quote: Quote | null) => void;
}

function Unseen({ project, preview, children }: { project: string; preview: Preview; children: string }) {
  return (
    <EmptyState
      action={
        <Button icon={<Icon name="download" size={14} />} href={rawUrl(project, preview.path, preview.commit, true)}>
          {t("common.download")}
        </Button>
      }
    >
      {children}
    </EmptyState>
  );
}

export const FilePreview = memo(function FilePreview({ project, tree, preview, body, cited, onQuote }: FilePreviewProps) {
  if (preview.state === "running")
    return (
      <div className={styles.waiting} role="status">
        <Spin />
        {t("preview.making")}
      </div>
    );
  if (preview.state === "failed")
    return (
      <Unseen project={project} preview={preview}>
        {preview.reason ?? t("preview.failed")}
      </Unseen>
    );
  switch (preview.view) {
    case "none":
      return (
        <Unseen project={project} preview={preview}>
          {t("preview.unsupported")}
        </Unseen>
      );
    case "image":
      return (
        <div className={styles.desk}>
          <img className={styles.picture} src={rawUrl(project, preview.path, preview.commit)} alt={baseOf(preview.path)} />
        </div>
      );
    case "pdf":
      return <PdfView key={preview.blob_id} project={project} preview={preview} cited={cited} />;
    case "sheets":
      return <SheetView key={preview.path} sheets={preview.sheets ?? []} cited={cited} onQuote={onQuote} />;
    case "text":
      return (
        <>
          {preview.truncated && <Alert type="warning" showIcon style={{ marginBottom: 14 }} message={t("preview.partialFile")} />}
          {preview.kind === "markdown" ? (
            <div className={styles.article}>
              <MarkdownView project={project} path={preview.path} tree={tree} body={body} />
            </div>
          ) : (
            <CodeView text={preview.text ?? ""} />
          )}
        </>
      );
  }
});
