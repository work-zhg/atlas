"use client";

/** 看板列表：全部、收藏、我创建的、草稿；能搜、按分组筛。点一行打开。 */
import {
  CountFilter,
  DataTable,
  EmptyState,
  Icon,
  ListToolbar,
  PageHead,
  PersonAvatar,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Select } from "antd";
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
  const star = async (d: DashboardBrief) => {
    await api.put(`/dashboards/${d.dashboard_uuid}/star`, { on: !d.starred });
    await qc.invalidateQueries({ queryKey: ["dashboards"] });
  };

  return (
    <div className="rp-page">
      <PageHead
        title="看板"
        extra={
          <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
            新建看板
          </Button>
        }
      />
      {summary.data?.counts.all === 0 ? (
        <div className="rp-panel">
          <EmptyState action={<Button onClick={() => setCreating(true)}>新建看板</Button>}>
            还没有看板。看板是一组图表，发布后企业里的人都能打开
          </EmptyState>
        </div>
      ) : (
        <>
          <ListToolbar>
            <SearchInput value={typed} onChange={setTyped} placeholder="搜索名称、描述" />
            <CountFilter<DashboardView>
              value={view}
              onChange={setView}
              options={VIEWS.map(([value, label]) => ({ value, label, count: summary.data?.counts[value] }))}
            />
            {!!summary.data?.groups.length && (
              <Select
                allowClear
                showSearch
                placeholder="分组"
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
            empty="没有匹配的看板"
            onOpen={(d) => router.push(`/dashboards/${d.dashboard_uuid}`)}
            columns={[
              {
                width: 44,
                render: (_, d) => (
                  <button
                    type="button"
                    className="rp-icon-btn"
                    aria-label={d.starred ? "取消收藏" : "收藏"}
                    style={{ color: d.starred ? "#f59e0b" : "var(--fg-4)" }}
                    onClick={(e) => {
                      e.stopPropagation();
                      void star(d);
                    }}
                  >
                    <Icon name="star" size={16} fill={d.starred ? "#f59e0b" : undefined} />
                  </button>
                ),
              },
              {
                title: "名称",
                render: (_, d) => (
                  <div>
                    <span className="rp-row" style={{ gap: 8 }}>
                      <b style={{ fontWeight: 600 }}>{d.name}</b>
                      {d.status === "draft" && <span className="rp-pill" data-tone="warn">草稿</span>}
                      {d.preset && <span className="rp-pill">系统预置</span>}
                    </span>
                    {d.description && <div className="rp-xs rp-muted rp-ellipsis">{d.description}</div>}
                  </div>
                ),
              },
              { title: "分组", dataIndex: "group", width: 140, render: (g: string | null) => g ?? <span className="rp-muted">—</span> },
              { title: "图表", dataIndex: "charts_count", width: 80, align: "right" },
              {
                title: "负责人",
                width: 160,
                render: (_, d) =>
                  d.preset ? (
                    <span className="rp-muted">—</span>
                  ) : (
                    <span className="rp-row" style={{ gap: 6 }}>
                      <PersonAvatar name={d.owner_name} size={20} />
                      {d.owner_name}
                    </span>
                  ),
              },
              {
                title: "更新时间",
                dataIndex: "updated_at",
                width: 120,
                render: (t: string) => <span title={t}>{relTime(t)}</span>,
              },
            ]}
          />
        </>
      )}
      <NewDashboardModal open={creating} onClose={() => setCreating(false)} />
    </div>
  );
}
