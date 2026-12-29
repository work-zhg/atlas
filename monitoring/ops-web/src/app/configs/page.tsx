"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, Icon, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Alert, App, Button, Descriptions, Drawer, Segmented, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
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
        title={t("rule.title")}
        extra={
          <Button type="primary" icon={<Icon name="plus" />} disabled={!can.own} title={can.ownHint} onClick={() => router.push("/configs/edit")}>
            {t("rule.new")}
          </Button>
        }
      />
      <ListToolbar>
        <Segmented<boolean>
          value={system}
          onChange={setSystem}
          options={[
            { value: false, label: t("rule.business") },
            { value: true, label: t("channel.systemAlerts") },
          ]}
        />
        <SearchInput value={search} onChange={setSearch} placeholder={t("rule.search")} />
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
      title: t("common.confirmDisable", { name: c.name }),
      content: t("rule.disableEffect"),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      onOk: () => act(() => monitoring.post(`/monitoring/configs/${c.config_uuid}/disable`), t("common.disabled")),
    });
  const remove = (c: ConfigRow) =>
    modal.confirm({
      title: t("common.confirmDelete", { name: c.name }),
      content: t("rule.deleteEffect"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () => act(() => monitoring.del(`/monitoring/configs/${c.config_uuid}`), t("common.deleted")),
    });

  return (
    <>
      {q.data && q.data.series > q.data.max_series * NEAR_LIMIT && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={t("rule.seriesNearLimit", { used: q.data.series, max: q.data.max_series })} />
      )}
      <DataTable<ConfigRow>
        rowKey="config_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        onOpen={open}
        empty={text ? t("rule.noMatch") : t("rule.none")}
        columns={[
          { title: t("rule.rule"), minWidth: 200, render: (_, c) => <NameCell name={c.name} sub={c.dimensions.join(" / ")} /> },
          { title: t("rule.conditions"), minWidth: 220, render: (_, c) => c.rules.map((r, i) => <div key={i}>{r}</div>) },
          { title: t("channel.title"), width: 150, render: (_, c) => c.channels.join(t("common.listSeparator")) || t("rule.defaultChannel") },
          {
            title: t("common.status"),
            minWidth: 170,
            render: (_, c) => (
              <>
                <StateTags row={c}>{c.firing > 0 && <Tag color="error">{t("rule.firingCount", { count: c.firing })}</Tag>}</StateTags>
                {c.state === "on" && !!c.collect?.failures && <div className="ops-sub ops-bad">{t("rule.runError", { error: c.collect.error })}</div>}
              </>
            ),
          },
          { title: t("common.updatedAt"), width: 180, render: (_, c) => dateTime(c.updated_at) },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, c) => (
              <RowActions
                items={[
                  { key: "open", label: can.own ? t("common.edit") : t("common.view"), primary: true, onClick: () => open(c) },
                  c.state !== "draft" && { key: "versions", label: t("rule.versions"), onClick: () => setVersionsOf(c) },
                  c.state === "off" && {
                    key: "enable",
                    label: t("common.enable"),
                    disabled: !can.own,
                    hint: can.ownHint,
                    onClick: () => void act(() => monitoring.post(`/monitoring/configs/${c.config_uuid}/enable`), t("rule.submitted")),
                  },
                  c.state === "on"
                    ? { key: "disable", label: t("common.disable"), danger: true, disabled: !can.own, hint: can.ownHint, onClick: () => disable(c) }
                    : { key: "delete", label: t("common.delete"), danger: true, disabled: !can.own, hint: can.ownHint, onClick: () => remove(c) },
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

const hold = (seconds: number) => (seconds ? t("time.minutes", { count: Math.round(seconds / 6) / 10 }) : "—");
const FIRING = <Tag color="error">{t("rule.firing")}</Tag>;
const NORMAL = <Tag color="success">{t("common.normal")}</Tag>;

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
        empty={search ? t("rule.noMatch") : t("rule.none")}
        columns={[
          { title: t("rule.rule"), minWidth: 260, render: (_, r) => <NameCell name={r.name} sub={r.summary} /> },
          { title: t("rule.severity"), width: 90, render: (_, r) => <LevelTag level={r.level} /> },
          { title: t("alert.lasted"), width: 120, render: (_, r) => hold(r.hold_seconds) },
          { title: t("common.status"), width: 100, render: (_, r) => (r.firing ? FIRING : NORMAL) },
          { title: t("common.actions"), width: 80, render: (_, r) => <RowActions items={[{ key: "view", label: t("common.view"), primary: true, onClick: () => setOpened(r) }]} /> },
        ]}
      />
      {opened && (
        <Drawer open width={600} title={opened.name} onClose={() => setOpened(null)}>
          <Descriptions
            column={1}
            items={[
              { key: "summary", label: t("common.notes"), children: opened.summary || "—" },
              { key: "level", label: t("rule.severity"), children: <LevelTag level={opened.level} /> },
              { key: "hold", label: t("alert.lasted"), children: hold(opened.hold_seconds) },
              { key: "status", label: t("common.status"), children: opened.firing ? FIRING : NORMAL },
            ]}
          />
          <div className="ops-subhead">PromQL</div>
          <pre className="ops-code">{opened.query}</pre>
        </Drawer>
      )}
    </>
  );
}
