"use client";

import { DataTable, errorText, Icon, ListToolbar, NameCell, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Segmented, Select, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { NewDashboardModal } from "@/components/DashboardSidebar";
import { api } from "@/lib/api";
import { relTime } from "@/lib/format";
import { useDashboards, useDashboardSummary } from "@/lib/hooks";
import type { DashboardBrief, DashboardView } from "@/lib/types";

const VIEWS: [DashboardView, string][] = [
  ["all", "全部"],
  ["starred", "收藏"],
  ["mine", "我创建的"],
  ["draft", "草稿"],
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
        title="看板"
        extra={
          <Button type="primary" icon={<Icon name="plus" />} onClick={() => setCreating(true)}>
            新建看板
          </Button>
        }
      />
      <ListToolbar>
        <SearchInput value={typed} onChange={setTyped} placeholder="搜索名称、描述" />
        <Segmented<DashboardView> value={view} onChange={setView} options={VIEWS.map(([value, label]) => ({ value, label }))} />
        {!!summary.data?.groups.length && (
          <Select
            allowClear
            showSearch
            placeholder="全部分组"
            style={{ width: 160 }}
            value={group}
            onChange={setGroup}
            options={summary.data.groups.map((g) => ({ value: g.name, label: g.name }))}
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
        empty={summary.data?.counts.all ? "没有符合条件的看板" : "暂无看板"}
        onOpen={(d) => router.push(`/dashboards/${d.dashboard_uuid}`)}
        columns={[
          {
            title: "看板",
            minWidth: 280,
            render: (_, d) => (
              <NameCell
                name={d.name}
                sub={d.description || undefined}
                tags={
                  <>
                    {d.status === "draft" && <Tag color="warning">草稿</Tag>}
                    {d.preset && <Tag>系统预置</Tag>}
                  </>
                }
              />
            ),
          },
          { title: "分组", dataIndex: "group", width: 140, render: (g: string | null) => g ?? "—" },
          { title: "负责人", width: 140, render: (_, d) => (d.preset ? "—" : d.owner_name) },
          { title: "更新时间", dataIndex: "updated_at", width: 130, render: (t: string) => <span title={t}>{relTime(t)}</span> },
          {
            title: "操作",
            width: 80,
            render: (_, d) => (
              <Button
                type="text"
                size="small"
                title={d.starred ? "取消收藏" : "收藏"}
                aria-label={d.starred ? "取消收藏" : "收藏"}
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
