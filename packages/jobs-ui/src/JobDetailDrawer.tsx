"use client";

import { DataTable } from "@atlas/ui";
import { Alert, Descriptions, Drawer } from "antd";

import { t } from "./i18n";
import type { JobReplica, JobRow } from "./api";
import { isFailing, JobStatus, useMono } from "./JobStatus";
import { clock, duration, schedule } from "./format";

export interface JobDetailDrawerProps {
  row: JobRow | undefined;
  open: boolean;
  onClose: () => void;
}

export function JobDetailDrawer({ row, open, onClose }: JobDetailDrawerProps) {
  const mono = useMono();
  return (
    <Drawer open={open} width={820} onClose={onClose} title={row?.description || row?.type}>
      {row && (
        <>
          {row.replicas
            .filter((r) => isFailing(r.job))
            .map(({ instance, job }) => (
              <Alert
                key={instance}
                type="error"
                showIcon
                style={{ marginBottom: 12 }}
                message={t("job.failing", { instance, count: job.consecutive_failures })}
                description={
                  job.last_error && (
                    <div style={{ ...mono, fontSize: 12, whiteSpace: "pre-wrap", wordBreak: "break-all" }}>{job.last_error}</div>
                  )
                }
              />
            ))}
          <Descriptions
            size="small"
            column={2}
            style={{ marginBottom: 16 }}
            items={[
              { key: "type", label: t("job.type"), children: <span style={mono}>{row.type}</span> },
              { key: "every", label: t("job.schedule"), children: schedule(row) },
            ]}
          />
          <DataTable<JobReplica>
            rowKey="instance"
            inset
            dataSource={row.replicas}
            columns={[
              { title: t("job.instance"), render: (_, r) => <span style={{ ...mono, fontSize: 12, wordBreak: "break-all" }}>{r.instance}</span> },
              { title: t("common.status"), width: 90, render: (_, r) => <JobStatus jobs={[r.job]} /> },
              { title: t("job.lastRun"), width: 140, render: (_, { job }) => (job.last_finished_at ? clock(job.last_finished_at) : "—") },
              {
                title: t("common.duration"),
                width: 90,
                align: "right",
                render: (_, { job }) => (job.last_duration_s === null ? "—" : duration(job.last_duration_s)),
              },
              { title: t("job.nextRun"), width: 140, render: (_, { job }) => (job.next_fire_at ? clock(job.next_fire_at) : "—") },
            ]}
          />
        </>
      )}
    </Drawer>
  );
}
