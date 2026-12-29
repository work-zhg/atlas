"use client";

import { Alert, Button } from "antd";
import type { MouseEvent, ReactNode } from "react";
import { useState } from "react";

import { t } from "./i18n";
import { copyText } from "./clipboard";
import { CopyGlyph } from "./glyphs";
import styles from "./ui.module.css";

interface RequestError {
  status: number;
  requestId: string;
}

const SHOWN = 8;

export function reportId(error: unknown): string {
  const { status = 0, requestId = "" } = (error ?? {}) as Partial<RequestError>;
  return status >= 500 ? requestId : "";
}

type Caught<T> = {} extends T ? T : T extends Error | null | undefined ? T : never;

export function errorText<T>(error: T & Caught<T>, lead = ""): ReactNode {
  const text = lead + (error instanceof Error ? error.message : String(error));
  const id = reportId(error);
  return id ? (
    <>
      {text}
      <RequestId id={id} />
    </>
  ) : (
    text
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <Alert
      type="error"
      showIcon
      message={errorText(error)}
      action={
        onRetry && (
          <Button size="small" onClick={onRetry}>
            {t("common.retry")}
          </Button>
        )
      }
      style={{ marginBottom: 16 }}
    />
  );
}

function RequestId({ id }: { id: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const copy = async (e: MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setState((await copyText(id)) ? "copied" : "failed");
  };
  return (
    <button type="button" className={styles.requestId} title={t("error.copyReference", { id })} onClick={copy}>
      {t("error.reference", { id: state === "failed" ? id : id.slice(0, SHOWN) })}
      {state === "copied" ? t("error.referenceCopied") : <CopyGlyph />}
    </button>
  );
}
