"use client";

import type { Engine, RuleRow, RuleState } from "@atlas/api-types/monitoring";
import { DataTable, Icon, ListToolbar, NameCell, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Select, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import styles from "@/components/biz.module.css";
import { useRuleActions } from "@/components/ruleActions";
import { LevelTag, RULE_STATES, RuleTags, SOURCE, sourceOf } from "@/components/tags";
import { VersionsDrawer } from "@/components/VersionsDrawer";
import { t } from "@/i18n";
import { useMe, useRules } from "@/lib/hooks";
import { useRoom } from "@/lib/room";

const ENGINES: Engine[] = ["sql", "promql"];

export default function RulesPage() {
  const router = useRouter();
  const actions = useRuleActions();
  const [typed, setTyped] = useState("");
  const [engine, setEngine] = useState<Engine>();
  const [state, setState] = useState<RuleState>();
  const [versions, setVersions] = useState<string | null>(null);
  const search = useDebounced(typed.trim(), 300);
  const paging = usePaging(JSON.stringify([search, engine, state]));
  const { data: me } = useMe();
  const { data, error, isLoading, refetch } = useRules({ search, engine, state }, paging.page);
  const { full, denied } = useRoom(data?.used);
  const hint = denied ?? full;
  const filtered = !!(search || engine || state);
  const open = (rule: RuleRow) => router.push(`/rules/${rule.rule_uuid}`);

  return (
    <>
      <PageHead
        title={t("rule.list")}
        extra={
          <Button type="primary" icon={<Icon name="plus" size={14} />} disabled={!!hint} title={hint} onClick={() => router.push("/rules/new")}>
            {t("rule.new")}
          </Button>
        }
      />
      <ListToolbar>
        <SearchInput value={typed} onChange={setTyped} placeholder={t("rule.search")} />
        {me?.platform && (
          <Select<Engine>
            allowClear
            value={engine}
            onChange={setEngine}
            placeholder={t("rule.anySource")}
            aria-label={t("rule.source")}
            popupMatchSelectWidth={false}
            style={{ minWidth: 140 }}
            options={ENGINES.map((value) => ({ value, label: SOURCE[value] }))}
          />
        )}
        <Select<RuleState>
          allowClear
          value={state}
          onChange={setState}
          placeholder={t("common.allStatuses")}
          aria-label={t("common.status")}
          popupMatchSelectWidth={false}
          style={{ minWidth: 130 }}
          options={RULE_STATES}
        />
      </ListToolbar>
      <DataTable<RuleRow>
        rowKey="rule_uuid"
        dataSource={data?.data}
        loading={isLoading}
        error={error}
        onRetry={() => void refetch()}
        empty={filtered ? t("rule.noMatch") : (denied ?? t("rule.none"))}
        pagination={paging.pagination(data?.total)}
        onOpen={open}
        scroll={{ x: "max-content" }}
        columns={[
          { title: t("rule.one"), minWidth: 220, render: (_, r) => <NameCell name={r.name} sub={sourceOf(r)} tags={r.builtin && <Tag>{t("common.builtIn")}</Tag>} /> },
          {
            title: t("rule.conditions"),
            minWidth: 200,
            render: (_, r) => (
              <div className={styles.conditions}>
                {r.conditions.map((c, i) => (
                  <span key={i}>
                    <LevelTag level={c.level} />
                    {c.text}
                  </span>
                ))}
              </div>
            ),
          },
          {
            title: t("rule.channels"),
            minWidth: 140,
            render: (_, r) =>
              r.unreachable ? <Tag color="error">{t("rule.unreachable")}</Tag> : <span className={styles.tags}>{r.channels.map((name) => <Tag key={name}>{name}</Tag>)}</span>,
          },
          {
            title: t("common.status"),
            minWidth: 130,
            render: (_, r) => (
              <>
                <RuleTags rule={r} firing={r.firing} />
                {r.trouble && <div className={styles.bad}>{r.trouble}</div>}
              </>
            ),
          },
          {
            title: t("common.actions"),
            width: 120,
            render: (_, r) => <RowActions items={[{ key: "edit", label: t("common.edit"), primary: true, onClick: () => open(r) }, ...actions(r, { full, versions: () => setVersions(r.rule_uuid) })]} />,
          },
        ]}
      />
      {versions && <VersionsDrawer id={versions} onClose={() => setVersions(null)} />}
    </>
  );
}
