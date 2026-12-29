"use client";

import { DataTable, errorText, Icon, ListToolbar, NameCell, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Segmented, Select, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { NewDashboardModal } from "@/components/DashboardSidebar";
import { api } from "@/lib/api";
import { relTime } from "@/lib/format";
import { useDashboards, useDashboardSummary } from "@/lib/hooks";
import type { DashboardBrief, DashboardView } from "@/lib/types";

const VIEWS: [DashboardView, string][] = [
  ["all", t("common.all")],
  ["starred", t("dashboard.favorites")],
  ["mine", t("dashboard.mine")],
  ["draft", t("common.draft")],
];

export default function DashboardsList() {
  const router = useRouter();
  const qc = useQueryClient();
  const [view, setView] = useState<DashboardView>("all");
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const [group, setGroup] = useState<string>();
  const [creating, setCreating] = useState(false);
  const paging = usePaging(JSON.stringify([view, group, q]));
  const summary = useDashboardSummary();
  const list = useDashboards({ view, group, q, sort: "updated", page: paging.page });
  const { message } = App.useApp();
  const star = async (d: DashboardBrief) => {
    try {
      await api.put(`/dashboards/${d.dashboard_uuid}/star`, { on: !d.starred });
      await qc.invalidateQueries({ queryKey: ["dashboards"] });
    } catch (e) {
      message.error(errorText(e));
    }
  };

  return (
    <div className="rp-page">
      <PageHead
        title={t("dashboard.title")}
        extra={
          <Button type="primary" icon={<Icon name="plus" />} onClick={() => setCreating(true)}>
            {t("dashboard.new")}
          </Button>
        }
      />
      <ListToolbar>
        <SearchInput value={typed} onChange={setTyped} placeholder={t("dashboard.search")} />
        <Segmented<DashboardView> value={view} onChange={setView} options={VIEWS.map(([value, label]) => ({ value, label }))} />
        {!!summary.data?.groups.length && (
          <Select
            allowClear
            showSearch
            placeholder={t("dashboard.allGroups")}
            style={{ width: 160 }}
            value={group}
            onChange={setGroup}
            options={summary.data.groups.map((g) => ({ value: g.name, label: g.title }))}
          />
        )}
      </ListToolbar>
      <DataTable<DashboardBrief>
        rowKey="dashboard_uuid"
        loading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        dataSource={list.data?.items}
        pagination={paging.pagination(list.data?.total)}
        empty={summary.data?.counts.all ? t("dashboard.noMatch") : t("dashboard.none")}
        onOpen={(d) => router.push(`/dashboards/${d.dashboard_uuid}`)}
        columns={[
          {
            title: t("dashboard.one"),
            minWidth: 280,
            render: (_, d) => (
              <NameCell
                name={d.name}
                sub={d.description || undefined}
                tags={
                  <>
                    {d.status === "draft" && <Tag color="warning">{t("common.draft")}</Tag>}
                    {d.preset && <Tag>{t("dataset.preset")}</Tag>}
                  </>
                }
              />
            ),
          },
          { title: t("dashboard.group"), dataIndex: "group_title", width: 140, render: (g: string | null) => g ?? "—" },
          { title: t("dashboard.owner"), width: 140, render: (_, d) => (d.preset ? "—" : d.owner_name) },
          { title: t("common.updatedAt"), dataIndex: "updated_at", width: 130, render: (t: string) => <span title={t}>{relTime(t)}</span> },
          {
            title: t("common.actions"),
            width: 80,
            render: (_, d) => (
              <Button
                type="text"
                size="small"
                title={d.starred ? t("dashboard.unfavorite") : t("dashboard.favorite")}
                aria-label={d.starred ? t("dashboard.unfavorite") : t("dashboard.favorite")}
                style={{ color: d.starred ? "#f59e0b" : "var(--fg-4)" }}
                icon={<Icon name="star" size={16} fill={d.starred ? "#f59e0b" : undefined} />}
                onClick={(e) => {
                  e.stopPropagation();
                  void star(d);
                }}
              />
            ),
          },
        ]}
      />
      <NewDashboardModal open={creating} onClose={() => setCreating(false)} />
    </div>
  );
}
