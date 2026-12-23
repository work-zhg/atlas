"use client";

/**
 * 数据平台 · 批次：每个主题的数据到哪天了，每天的批次成没成。点一个批次看里面的任务。
 */
import { DataTable, ListToolbar, PageHead, usePaging } from "@atlas/ui";
import { Segmented, Tag } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { ErrorBox } from "@/components/common";
import { BatchDrawer } from "@/components/pipeline/BatchDrawer";
import { BatchTag, elapsed } from "@/components/pipeline/tags";
import { dateTime } from "@/lib/format";
import { useBatches, useOverview, type Batch, type BatchKind, type Overview } from "@/lib/pipeline";

/** useSearchParams 要包在 Suspense 里，静态导出才不报错 */
export default function Page() {
  return (
    <Suspense>
      <RunsPage />
    </Suspense>
  );
}

function RunsPage() {
  const [kind, setKind] = useState<BatchKind | "">("");
  const paging = usePaging(kind);
  const q = useBatches(kind, paging.page);
  const overview = useOverview();
  const router = useRouter();
  // 打开的是哪个批次写在地址里：告警、补数据页能直接链过来
  const opened = useSearchParams().get("batch");
  const open = (id: string | null) => router.replace(id ? `/data/runs?batch=${id}` : "/data/runs", { scroll: false });

  return (
    <>
      <PageHead title="批次" sub="每天凌晨把业务系统前一天的数据搬进分析库、加工好、发布给各企业的报表。这里只有运行情况，看不到数据内容" />
      <ErrorBox error={overview.error} />
      {overview.data && <Topics data={overview.data} />}
      <ListToolbar>
        <Segmented
          value={kind}
          onChange={(v) => setKind(v as BatchKind | "")}
          options={[
            { value: "", label: "全部" },
            { value: "daily", label: "每日批次" },
            { value: "backfill", label: "补数据" },
          ]}
        />
      </ListToolbar>
      <DataTable<Batch>
        rowKey="batch_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        onOpen={(b) => open(b.batch_uuid)}
        empty="还没有批次。第一个会在明天凌晨自动开始"
        columns={[
          { title: "业务日期", dataIndex: "biz_date", width: 130 },
          { title: "来源", width: 110, render: (_, b) => (b.kind === "daily" ? "每日批次" : "补数据") },
          { title: "状态", width: 170, render: (_, b) => <BatchTag status={b.status} /> },
          {
            title: "任务",
            render: (_, b) => (
              <span className="ops-nw">
                {b.succeeded} / {b.total} 成功
                {b.failed > 0 && <span style={{ color: "var(--danger)" }}> · {b.failed} 个失败</span>}
              </span>
            ),
          },
          { title: "开始", render: (_, b) => <span className="ops-muted ops-nw">{dateTime(b.opened_at)}</span> },
          { title: "用时", width: 130, render: (_, b) => <span className="ops-nw">{elapsed(b.opened_at, b.finished_at)}</span> },
        ]}
      />
      {opened && <BatchDrawer id={opened} onClose={() => open(null)} />}
    </>
  );
}

/** 每个主题一行：数据到哪天、什么时候发布的、有没有晚 */
function Topics({ data }: { data: Overview }) {
  return (
    <div style={{ marginBottom: 20 }}>
      <DataTable
        rowKey="code"
        dataSource={data.topics}
        columns={[
          { title: "主题", dataIndex: "title" },
          {
            title: "数据到",
            render: (_, t) => (
              <span className="ops-row" style={{ gap: 8 }}>
                {t.biz_date ?? "还没有发布过"}
                {t.late ? <Tag color="error">晚了</Tag> : t.behind ? <Tag color="processing">{data.due} 的还在跑</Tag> : <Tag color="success">最新</Tag>}
              </span>
            ),
          },
          { title: "发布于", render: (_, t) => <span className="ops-muted">{dateTime(t.released_at)}</span> },
          { title: "最晚几点", width: 120, render: (_, t) => t.deadline },
        ]}
      />
    </div>
  );
}
