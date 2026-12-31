"use client";

import { ErrorBox, errorText, PageHead } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Result } from "antd";

import { t } from "@/i18n";

import { Refused } from "./Refused";

const LIST = "/datasets";

export function DatasetUnavailable({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (error instanceof ApiError && error.code === "NO_DATA_PERMISSION") return <Refused back={LIST} title={t("dataset.title")} why={errorText(error)} />;
  return (
    <>
      <PageHead back={LIST} title={t("dataset.title")} />
      {error instanceof ApiError && error.status === 404 ? <Result status="404" title={t("dataset.missing")} /> : <ErrorBox error={error} onRetry={onRetry} />}
    </>
  );
}
