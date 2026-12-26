"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, Icon, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Alert, App, Button, Descriptions, Drawer, Segmented, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { LevelTag, StateTags } from "@/components/tags";
import { VersionsDrawer } from "@/components/VersionsDrawer";
import { monitoring, useCan } from "@/lib/api";
import { type BaseRule, type ConfigRow, useAct, useBaseRules, useConfigs } from "@/lib/monitoring";

export default function RulesPage() {
  const can = useCan();
  const router = useRouter();
  const [system, setSystem] = useState(false);
  const [search, setSearch] = useState("");
  return (
    <>
      <PageHead
        title="告警规则"
        extra={
          <Button type="primary" icon={<Icon name="plus" />} disabled={!can.own} title={can.ownHint} onClick={() => router.push("/configs/edit")}>
            新建规则
          </Button>
        }
      />
      <ListToolbar>
        <Segmented<boolean>
          value={system}
          onChange={setSystem}
          options={[
            { value: false, label: "业务告警" },
            { value: true, label: "系统告警" },
          ]}
        />
        <SearchInput value={search} onChange={setSearch} placeholder="搜索规则名称" />
      </ListToolbar>
      {system ? <SystemRules search={search.trim().toLowerCase()} /> : <BusinessRules search={search} />}
    </>
  );
}

const NEAR_LIMIT = 0.8;

function BusinessRules({ search }: { search: string }) {
  const router = useRouter();
  const can = useCan();
  const { modal } = App.useApp();
  const act = useAct();
  const [versionsOf, setVersionsOf] = useState<ConfigRow | null>(null);
  const text = useDebounced(search.trim(), 300);
  const paging = usePaging(text);
  const q = useConfigs(text, paging.page);
  const open = (c: ConfigRow) => router.push(`/configs/edit?id=${c.config_uuid}`);

  const disable = (c: ConfigRow) =>
    modal.confirm({
      title: `停用「${c.name}」？`,
      content: "停用后不再执行查询和发送通知，触发中的告警同时结束。",
      okText: "停用",
      okButtonProps: { danger: true },
      onOk: () => act(() => monitoring.post(`/monitoring/configs/${c.config_uuid}/disable`), "已停用"),
    });
  const remove = (c: ConfigRow) =>
    modal.confirm({
      title: `删除「${c.name}」？`,
      content: "规则和全部版本将被删除，不可恢复。已产生的告警记录保留。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: () => act(() => monitoring.del(`/monitoring/configs/${c.config_uuid}`), "已删除"),
    });

  return (
    <>
      {q.data && q.data.series > q.data.max_series * NEAR_LIMIT && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={`时间序列已使用 ${q.data.series} / ${q.data.max_series}，接近上限`} />
      )}
      <DataTable<ConfigRow>
        rowKey="config_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        onOpen={open}
        empty={text ? "没有符合条件的规则" : "暂无规则"}
        columns={[
          { title: "规则", minWidth: 200, render: (_, c) => <NameCell name={c.name} sub={c.dimensions.join(" / ")} /> },
          { title: "触发条件", minWidth: 220, render: (_, c) => c.rules.map((r, i) => <div key={i}>{r}</div>) },
          { title: "通知渠道", width: 150, render: (_, c) => c.channels.join("、") || "默认渠道" },
          {
            title: "状态",
            minWidth: 170,
            render: (_, c) => (
              <>
                <StateTags row={c}>{c.firing > 0 && <Tag color="error">触发中 {c.firing}</Tag>}</StateTags>
                {c.state === "on" && !!c.collect?.failures && <div className="ops-sub ops-bad">执行异常：{c.collect.error}</div>}
              </>
            ),
          },
          { title: "更新时间", width: 180, render: (_, c) => dateTime(c.updated_at) },
          {
            title: "操作",
            width: 110,
            render: (_, c) => (
              <RowActions
                items={[
                  { key: "open", label: can.own ? "编辑" : "查看", primary: true, onClick: () => open(c) },
                  c.state !== "draft" && { key: "versions", label: "版本记录", onClick: () => setVersionsOf(c) },
                  c.state === "off" && {
                    key: "enable",
                    label: "启用",
                    disabled: !can.own,
                    hint: can.ownHint,
                    onClick: () => void act(() => monitoring.post(`/monitoring/configs/${c.config_uuid}/enable`), "已提交，预计 1～2 分钟生效"),
                  },
                  c.state === "on"
                    ? { key: "disable", label: "停用", danger: true, disabled: !can.own, hint: can.ownHint, onClick: () => disable(c) }
                    : { key: "delete", label: "删除", danger: true, disabled: !can.own, hint: can.ownHint, onClick: () => remove(c) },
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

const hold = (seconds: number) => (seconds ? `${Math.round(seconds / 6) / 10} 分钟` : "—");
const FIRING = <Tag color="error">触发中</Tag>;
const NORMAL = <Tag color="success">正常</Tag>;

function SystemRules({ search }: { search: string }) {
  const q = useBaseRules(true);
  const [opened, setOpened] = useState<BaseRule | null>(null);
  return (
    <>
      <DataTable<BaseRule>
        rowKey={(r) => `${r.name}:${r.query}`}
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data.filter((r) => `${r.name} ${r.summary}`.toLowerCase().includes(search))}
        pagination={LOCAL_PAGING}
        onOpen={setOpened}
        empty={search ? "没有符合条件的规则" : "暂无规则"}
        columns={[
          { title: "规则", minWidth: 260, render: (_, r) => <NameCell name={r.name} sub={r.summary} /> },
          { title: "级别", width: 90, render: (_, r) => <LevelTag level={r.level} /> },
          { title: "持续时间", width: 120, render: (_, r) => hold(r.hold_seconds) },
          { title: "状态", width: 100, render: (_, r) => (r.firing ? FIRING : NORMAL) },
          { title: "操作", width: 80, render: (_, r) => <RowActions items={[{ key: "view", label: "查看", primary: true, onClick: () => setOpened(r) }]} /> },
        ]}
      />
      {opened && (
        <Drawer open width={600} title={opened.name} onClose={() => setOpened(null)}>
          <Descriptions
            column={1}
            items={[
              { key: "summary", label: "说明", children: opened.summary || "—" },
              { key: "level", label: "级别", children: <LevelTag level={opened.level} /> },
              { key: "hold", label: "持续时间", children: hold(opened.hold_seconds) },
              { key: "status", label: "状态", children: opened.firing ? FIRING : NORMAL },
            ]}
          />
          <div className="ops-subhead">PromQL</div>
          <pre className="ops-code">{opened.query}</pre>
        </Drawer>
      )}
    </>
  );
}
