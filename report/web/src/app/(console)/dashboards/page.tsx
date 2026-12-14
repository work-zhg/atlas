"use client";

/** 看板列表：全部、收藏、我创建的、草稿；能搜、按分组筛。点一行打开。 */
import { useQueryClient } from "@tanstack/react-query";
import { Button, Empty, Input, Segmented, Select, Table } from "antd";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { Avatar } from "@/components/common";
import { NewDashboardModal } from "@/components/DashboardSidebar";
import { Icon } from "@/components/Icon";
import { api } from "@/lib/api";
import { relTime } from "@/lib/format";
import { useDashboards } from "@/lib/hooks";
import type { DashboardBrief } from "@/lib/types";

type Tab = "all" | "starred" | "mine" | "draft";

const TABS: [Tab, string, (d: DashboardBrief) => boolean][] = [
  ["all", "全部", () => true],
  ["starred", "收藏", (d) => d.starred],
  ["mine", "我创建的", (d) => d.mine],
  ["draft", "草稿", (d) => d.status === "draft"],
];

export default function DashboardsList() {
  const { data = [], isLoading } = useDashboards();
  const router = useRouter();
  const qc = useQueryClient();
  const [tab, setTab] = useState<Tab>("all");
  const [q, setQ] = useState("");
  const [group, setGroup] = useState<string>();
  const [creating, setCreating] = useState(false);
  const groups = useMemo(() => [...new Set(data.map((d) => d.group).filter((g): g is string => !!g))].sort(), [data]);
  const test = TABS.find((t) => t[0] === tab)![2];
  const shown = data.filter(
    (d) =>
      test(d) &&
      (!group || d.group === group) &&
      (!q || `${d.name} ${d.description ?? ""}`.toLowerCase().includes(q.toLowerCase())),
  );
  const star = async (d: DashboardBrief) => {
    await api.put(`/dashboards/${d.dashboard_uuid}/star`, { on: !d.starred });
    await qc.invalidateQueries({ queryKey: ["dashboards"] });
  };

  return (
    <div className="rp-page">
      <div className="rp-page-head">
        <h1 className="rp-grow">看板</h1>
        <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
          新建看板
        </Button>
      </div>
      {!isLoading && data.length === 0 ? (
        <div className="rp-panel" style={{ padding: 48 }}>
          <Empty description="还没有看板">
            <Button type="primary" onClick={() => setCreating(true)}>
              新建看板
            </Button>
          </Empty>
        </div>
      ) : (
        <>
          <div className="rp-row" style={{ marginBottom: 12 }}>
            <Segmented<Tab>
              value={tab}
              onChange={setTab}
              options={TABS.map(([v, label, f]) => ({ value: v, label: `${label} ${data.filter(f).length}` }))}
            />
            <span className="rp-grow" />
            {groups.length > 0 && (
              <Select allowClear placeholder="分组" style={{ width: 140 }} value={group} onChange={setGroup} options={groups.map((g) => ({ value: g, label: g }))} />
            )}
            <Input allowClear prefix={<Icon name="search" size={14} />} placeholder="搜索看板" style={{ width: 240 }} value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Table<DashboardBrief>
            rowKey="dashboard_uuid"
            loading={isLoading}
            dataSource={shown}
            pagination={shown.length > 20 ? { pageSize: 20, size: "small" } : false}
            locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="没有匹配的看板" /> }}
            onRow={(d) => ({ onClick: () => router.push(`/dashboards/${d.dashboard_uuid}`), style: { cursor: "pointer" } })}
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
                render: (_, d) => (
                  <span className="rp-row" style={{ gap: 6 }}>
                    <Avatar name={d.owner_name} size={20} />
                    {d.owner_name}
                  </span>
                ),
              },
              {
                title: "更新时间",
                dataIndex: "updated_at",
                width: 120,
                sorter: (a, b) => a.updated_at.localeCompare(b.updated_at),
                defaultSortOrder: "descend",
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
