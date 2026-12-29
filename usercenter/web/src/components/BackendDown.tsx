"use client";

import { errorText } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Button, Result } from "antd";

import { t } from "@/i18n";


export function isAuthRedirect(e: unknown): boolean {
  return e instanceof ApiError && (e.status === 401 || e.code === "PASSWORD_CHANGE_REQUIRED");
}

export function BackendDown({ error, onRetry, retrying }: { error: unknown; onRetry: () => void; retrying?: boolean }) {
  const status = error instanceof ApiError ? error.status : 0;
  const gateway = status === 502 || status === 503 || status === 504;
  return (
    <Result
      status="warning"
      style={{ marginTop: 80 }}
      title={gateway || !status ? t("backend.down") : t("common.loadFailed")}
      subTitle={
        status ? errorText(error) : t("backend.downHint")
      }
      extra={
        <Button type="primary" loading={retrying} onClick={onRetry}>
          {t("common.retry")}
        </Button>
      }
    />
  );
}
