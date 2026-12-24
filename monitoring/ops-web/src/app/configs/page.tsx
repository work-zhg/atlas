"use client";

/**
 * 监控告警 · 告警配置：一条配置里有查什么数、多少算超、超了通知谁。基础告警在代码仓库里，这里只能看。
 */
import { dateTime } from "@atlas/ops-ui";
import { DataTable, Icon, ListToolbar, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { App, Button, Segmented, Tag } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { holdText, LevelTag, StateTags } from "@/components/tags";
import { VersionsDrawer } from "@/components/VersionsDrawer";
import { ADMIN_TIP, useAct, useBaseRules, useConfigs, useMonitoring, type BaseRule, type ConfigRow } from "@/lib/monitoring";

type Tab = "business" | "base";

export default function Page() {
  return (
    <Suspense>
      <ConfigsPage />
    </Suspense>
  );
}

function ConfigsPage() {
  const router = useRouter();
  const tab: Tab = useSearchParams().get("tab") === "base" ? "base" : "business";
  const { owner } = useMonitoring();
  return (
    <>
      <PageHead
        title="告警配置"
        sub={tab === "business" ? "查什么数、多少算超、超了通知谁，改完发布就生效" : "平台自己坏没坏，规则在代码仓库里、随部署更新，这里只能看"}
        extra={
          tab === "business" && (
            <Button type="primary" icon={<Icon name="plus" size={14} />} disabled={!owner} title={owner ? undefined : ADMIN_TIP} onClick={() => router.push("/configs/edit")}>
              新建告警
            </Button>
          )
        }
      />
      <ListToolbar>
        <Segmented<Tab>
          value={tab}
          onChange={(t) => router.replace(`/configs?tab=${t}`)}
          options={[
            { value: "business", label: "业务告警" },
            { value: "base", label: "基础告警" },
          ]}
        />
      </ListToolbar>
      {tab === "business" ? <Business /> : <Base />}
    </>
  );
}

function Business() {
  const router = useRouter();
  const { owner } = useMonitoring();
  const { modal } = App.useApp();
  const act = useAct();
  const [search, setSearch] = useState("");
  const [versionsOf, setVersionsOf] = useState<ConfigRow | null>(null);
  const text = useDebounced(search, 300);
  const paging = usePaging(text);
  const q = useConfigs(text, paging.page);
  const open = (c: ConfigRow) => router.push(`/configs/edit?id=${c.config_uuid}`);

  const disable = (c: ConfigRow) =>
    modal.confirm({
      title: `停用「${c.name}」？`,
      content: "不再查数、不再告警；正在触发的一起结束，不发恢复通知。随时可以再启用。",
      okText: "停用",
      okButtonProps: { danger: true },
      onOk: () => act((api) => api.post(`/monitoring/configs/${c.config_uuid}/disable`), "已停用"),
    });
  const remove = (c: ConfigRow) =>
    modal.confirm({
      title: `删除「${c.name}」？`,
      content: "配置和每一版都删掉，不能恢复。告警历史保留。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: () => act((api) => api.del(`/monitoring/configs/${c.config_uuid}`), "已删除"),
    });

  return (
    <>
      <ListToolbar extra={q.data && q.data.series > q.data.max_series * 0.8 && <span className="ops-sub">SQL 指标占了 {q.data.series} / {q.data.max_series} 条时间序列，快到上限了</span>}>
        <SearchInput value={search} onChange={setSearch} placeholder="搜名称" />
      </ListToolbar>
      <DataTable<ConfigRow>
        rowKey="config_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        onOpen={open}
        empty={text ? "没有这个名称的告警" : "还没有业务告警，点「新建告警」加一条"}
        columns={[
          {
            title: "名称",
            render: (_, c) => (
              <>
                <div>{c.name}</div>
                <StateTags row={c} />
              </>
            ),
          },
          {
            title: "触发条件",
            render: (_, c) => (
              <>
                {c.rules.map((r, i) => (
                  <div key={i}>{r}</div>
                ))}
                {c.dimensions.length > 0 && <div className="ops-sub">每个 {c.dimensions.join(" / ")} 单独算</div>}
              </>
            ),
          },
          { title: "通知", width: 140, render: (_, c) => c.channels.join("、") || "运维群" },
          {
            title: "现在",
            width: 130,
            render: (_, c) => (
              <>
                {c.firing ? <Tag color="error">{c.firing} 个在触发</Tag> : <span className="ops-muted">没有触发</span>}
                <div className="ops-sub">近 7 天 {c.week} 次</div>
              </>
            ),
          },
          { title: "最近查询", width: 200, render: (_, c) => <Collected row={c} /> },
          {
            width: 120,
            render: (_, c) => (
              <RowActions
                items={[
                  { key: "open", label: owner ? "编辑" : "查看", primary: true, onClick: () => open(c) },
                  c.state !== "draft" && { key: "versions", label: "历史版本", onClick: () => setVersionsOf(c) },
                  owner && c.state === "off" && { key: "enable", label: "启用", onClick: () => void act((api) => api.post(`/monitoring/configs/${c.config_uuid}/enable`), "正在生效，一般一两分钟") },
                  owner && c.state === "on" && { key: "disable", label: "停用", danger: true, onClick: () => disable(c) },
                  owner && c.state !== "on" && { key: "delete", label: "删除", danger: true, onClick: () => remove(c) },
                ]}
              />
            ),
          },
        ]}
      />
      {versionsOf && <VersionsDrawer config={versionsOf} onClose={() => setVersionsOf(null)} />}
    </>
  );
}

function Collected({ row }: { row: ConfigRow }) {
  const c = row.collect;
  if (row.source === "promql") return <span className="ops-muted">Prometheus 自己算</span>;
  if (!c?.last_run_at) return <span className="ops-muted">{row.state === "on" ? "马上开始" : "—"}</span>;
  if (c.failures)
    return (
      <>
        <Tag color="error">连着 {c.failures} 次没成</Tag>
        <div className="ops-sub">{c.error}</div>
      </>
    );
  return <span className="ops-muted">{dateTime(c.ok_at)}</span>;
}

function Base() {
  const q = useBaseRules();
  return (
    <DataTable<BaseRule>
      rowKey={(r) => `${r.name}:${r.query}`}
      loading={q.isLoading}
      error={q.error}
      onRetry={() => void q.refetch()}
      dataSource={q.data?.data}
      empty="Prometheus 还没有加载基础告警规则"
      expandable={{ expandedRowRender: (r) => <pre className="ops-code">{r.query}</pre> }}
      columns={[
        {
          title: "名称",
          render: (_, r) => (
            <>
              {r.name}
              <div className="ops-sub">{r.summary}</div>
            </>
          ),
        },
        { title: "级别", width: 100, render: (_, r) => <LevelTag level={r.level} /> },
        { title: "多久算数", width: 140, render: (_, r) => holdText(r.hold_seconds) },
        { title: "现在", width: 120, render: (_, r) => (r.firing ? <Tag color="error">正在触发</Tag> : <span className="ops-muted">没有触发</span>) },
        { title: "近 7 天", width: 100, render: (_, r) => `${r.week} 次` },
      ]}
    />
  );
}
