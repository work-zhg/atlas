"use client";

import type { RecordOut } from "@atlas/api-types/message";
import { Tag } from "antd";

const TONE: Record<RecordOut["status"], string | undefined> = {
  sent: "success",
  handed: "success",
  sending: "processing",
  handling: "processing",
  partial: "warning",
  unmatched: "warning",
  unknown: "warning",
  held: "warning",
  failed: "error",
  stuck: "error",
  expired: undefined,
  ignored: undefined,
};

export function RecordStatus({ record }: { record: Pick<RecordOut, "status" | "status_name"> }) {
  return <Tag color={TONE[record.status]}>{record.status_name}</Tag>;
}
