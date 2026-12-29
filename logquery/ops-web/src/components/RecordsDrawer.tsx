"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, usePaging } from "@atlas/ui";
import { Drawer, Tag } from "antd";

import { t } from "@/i18n";
import { levelOf, type QueryRecord, useRecords } from "@/lib/logs";

const conditions = (r: QueryRecord) =>
  [r.request_id && t("record.requestId", { id: r.request_id }), r.text && t("record.keyword", { text: r.text }), r.service && t("record.service", { service: r.service }), r.level && t("record.level", { level: levelOf(r.level).label })].filter((x): x is string => Boolean(x));

export function RecordsDrawer({ onClose }: { onClose: () => void }) {
  const paging = usePaging();
  const q = useRecords(paging.page);
  return (
    <Drawer open width={900} title={t("record.title")} onClose={onClose}>
      <DataTable<QueryRecord>
        inset
        rowKey="record_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty={t("record.none")}
        columns={[
          { title: t("record.actor"), width: 130, dataIndex: "operator" },
          { title: t("record.query"), minWidth: 220, render: (_, r) => <div style={{ wordBreak: "break-all" }}>{conditions(r).join(t("common.clauseSeparator")) || t("record.allLogs")}</div> },
          {
            title: t("record.range"),
            width: 180,
            render: (_, r) => (
              <>
                <div>{dateTime(r.range_start)}</div>
                <div>{dateTime(r.range_end)}</div>
              </>
            ),
          },
          { title: t("common.result"), width: 100, render: (_, r) => (r.rows === null ? <Tag color="error">{t("common.failed")}</Tag> : t("record.rows", { count: r.rows })) },
          { title: t("record.time"), width: 180, render: (_, r) => dateTime(r.created_at) },
        ]}
      />
    </Drawer>
  );
}
