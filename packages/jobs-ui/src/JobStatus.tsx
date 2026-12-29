"use client";

import { Tag, theme } from "antd";

import { t } from "./i18n";
import type { InstanceJobOut, JobReplica } from "./api";

export function useMono() {
  const { token } = theme.useToken();
  return { fontFamily: token.fontFamilyCode };
}

export const isFailing = (job: InstanceJobOut) => job.consecutive_failures > 0;

export function JobStatus({ jobs }: { jobs: InstanceJobOut[] }) {
  if (jobs.some(isFailing)) return <Tag color="error">{t("common.abnormal")}</Tag>;
  if (jobs.some((j) => j.running)) return <Tag color="processing">{t("common.running")}</Tag>;
  return <Tag color="success">{t("common.normal")}</Tag>;
}

export const latestRun = (replicas: JobReplica[]) =>
  replicas
    .map((r) => r.job)
    .filter((j) => j.last_finished_at !== null)
    .sort((a, b) => Date.parse(b.last_finished_at!) - Date.parse(a.last_finished_at!))[0];
