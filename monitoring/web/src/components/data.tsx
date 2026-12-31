import { dateTime } from "@atlas/ui";
import { Alert } from "antd";

import { t } from "@/i18n";

import styles from "./biz.module.css";

export function DataLate({ until }: { until: string | null | undefined }) {
  return until ? <Alert className={styles.notice} type="warning" showIcon message={t("data.late", { at: dateTime(until) })} /> : null;
}
