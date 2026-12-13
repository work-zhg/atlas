"use client";

import { Button } from "antd";
import { useState } from "react";

import { NewDashboardModal } from "@/components/DashboardSidebar";
import { Icon } from "@/components/Icon";
import { useDashboards } from "@/lib/hooks";

export default function DashboardsHome() {
  const { data = [] } = useDashboards();
  const [creating, setCreating] = useState(false);
  return (
    <div className="rp-empty">
      <Icon name="board" size={36} />
      <h2>{data.length ? "从左边选一个看板" : "还没有看板"}</h2>
      <p className="rp-sm">看板是一组图表、排版和一排筛选器。任何人都能建，在自己能看的数据集上拼图。</p>
      <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
        新建看板
      </Button>
      <NewDashboardModal open={creating} onClose={() => setCreating(false)} />
    </div>
  );
}
