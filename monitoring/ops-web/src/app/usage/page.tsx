"use client";

import type { CompanyUsageOut as Company } from "@atlas/api-types/monitoring";
import { dateTime } from "@atlas/ops-ui";
import { CountFilter, DataTable, ListToolbar, NameCell, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { useUsage } from "@/lib/monitoring";

type Shown = "all" | "failing";

const NEAR_LIMIT = 0.8;

function Used({ count, most }: { count: number; most: number | undefined }) {
  const text = most ? t("usage.ofLimit", { used: count, most }) : String(count);
  return most && count >= most * NEAR_LIMIT ? <span className="ops-bad">{text}</span> : text;
}

function StateOf({ company: c }: { company: Company }) {
  if (c.failures > 0) {
    return (
      <>
        <Tag color="error">{t("usage.failedTimes", { count: c.failures })}</Tag>
        {c.error && <div className="ops-sub">{c.error}</div>}
      </>
    );
  }
  return c.evaluated_at ? <Tag color="success">{t("common.normal")}</Tag> : <Tag>{t("usage.notYet")}</Tag>;
}

export default function UsagePage() {
  const [shown, setShown] = useState<Shown>("all");
  const [typed, setTyped] = useState("");
  const search = useDebounced(typed.trim(), 300);
  const paging = usePaging(`${shown}:${search}`);
  const q = useUsage(search, shown === "failing", paging.page);
  const limits = q.data?.limits;
  return (
    <>
      <PageHead title={t("usage.title")} />
      <ListToolbar>
        <SearchInput value={typed} onChange={setTyped} placeholder={t("usage.search")} />
        <CountFilter<Shown>
          value={shown}
          onChange={setShown}
          options={[
            { value: "all", label: t("common.all") },
            { value: "failing", label: t("usage.failing") },
          ]}
        />
      </ListToolbar>
      <DataTable<Company>
        rowKey="tenant_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty={search || shown === "failing" ? t("usage.noMatch") : t("usage.none")}
        scroll={{ x: "max-content" }}
        columns={[
          { title: t("common.organization"), minWidth: 160, render: (_, c) => <NameCell name={c.name || c.tenant_uuid} /> },
          { title: t("common.status"), minWidth: 150, render: (_, c) => <StateOf company={c} /> },
          { title: t("usage.rules"), width: 90, render: (_, c) => <Used count={c.rules} most={limits?.rules} /> },
          { title: t("usage.running"), width: 80, dataIndex: "running" },
          { title: t("rule.firing"), width: 80, dataIndex: "firing" },
          { title: t("usage.channels"), width: 100, render: (_, c) => <Used count={c.channels} most={limits?.channels} /> },
          { title: t("usage.lastHour"), width: 140, render: (_, c) => <Used count={c.notices} most={limits?.notices} /> },
          { title: t("usage.dataUntil"), width: 110, render: (_, c) => c.data_until ?? "—" },
          { title: t("usage.checkedAt"), width: 170, render: (_, c) => dateTime(c.evaluated_at) },
        ]}
      />
    </>
  );
}
