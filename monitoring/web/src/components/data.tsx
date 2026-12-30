"use client";

import type { DataOut } from "@atlas/api-types/monitoring";
import { Alert } from "antd";

import { t } from "@/i18n";

import styles from "./biz.module.css";

export function DataUntil({ until }: { until: string | null | undefined }) {
  return until ? <span className={styles.sub}>{t("data.until", { day: until })}</span> : null;
}

export function DataLate({ data }: { data: DataOut | undefined }) {
  return data?.late ? <Alert className={styles.notice} type="warning" showIcon message={t("data.late", { day: data.late })} /> : null;
}
