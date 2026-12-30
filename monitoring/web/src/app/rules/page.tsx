"use client";

import type { RuleRow, RuleState } from "@atlas/api-types/monitoring";
import { DataTable, dateTime, Icon, ListToolbar, NameCell, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Select, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import styles from "@/components/biz.module.css";
import { CategorySelect } from "@/components/CategorySelect";
import { useRuleActions } from "@/components/ruleActions";
import { LevelTag, RULE_STATES, RuleTags } from "@/components/tags";
import { VersionsDrawer } from "@/components/VersionsDrawer";
import { t } from "@/i18n";
import { useCatalog, useMe, useRules } from "@/lib/hooks";

export default function RulesPage() {
  const router = useRouter();
  const actions = useRuleActions();
  const [typed, setTyped] = useState("");
  const [category, setCategory] = useState<string>();
  const [state, setState] = useState<RuleState>();
  const [versions, setVersions] = useState<string | null>(null);
  const search = useDebounced(typed.trim(), 300);
  const paging = usePaging(JSON.stringify([search, category, state]));
  const { data: me } = useMe();
  const { data: catalog } = useCatalog();
  const { data, error, isLoading, refetch } = useRules({ search, category, state }, paging.page);
  const filtered = !!(search || category || state);
  const limits = catalog?.limits;
  const full = limits && limits.rules >= limits.max_rules ? t("rule.full", { count: limits.max_rules }) : undefined;
  const manages = me?.categories.some((c) => c.manage);
  const hint = manages ? full : t("common.noEditAccess");

  const create = (
    <Button type="primary" icon={<Icon name="plus" size={14} />} disabled={!!hint} title={hint} onClick={() => router.push("/rules/new")}>
      {t("rule.new")}
    </Button>
  );
  const open = (rule: RuleRow) => router.push(`/rules/${rule.rule_uuid}`);

  return (
    <>
      <PageHead title={t("rule.list")} extra={create} />
      <ListToolbar>
        <SearchInput value={typed} onChange={setTyped} placeholder={t("rule.search")} />
        <CategorySelect value={category} onChange={setCategory} />
        <Select<RuleState>
          allowClear
          value={state}
          onChange={setState}
          placeholder={t("common.allStatuses")}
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
        empty={filtered ? t("rule.noMatch") : t("rule.none")}
        pagination={paging.pagination(data?.total)}
        onOpen={open}
        scroll={{ x: "max-content" }}
        columns={[
          { title: t("rule.one"), minWidth: 220, render: (_, r) => <NameCell name={r.name} sub={r.summary.join(" · ")} /> },
          { title: t("category.title"), width: 100, render: (_, r) => r.category.title },
          {
            title: t("rule.conditions"),
            minWidth: 170,
            render: (_, r) => (
              <div className={styles.conditions}>
                {r.conditions.map((c) => (
                  <span key={c.level} className={styles.condition}>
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
                {r.problem && <div className={styles.bad}>{r.problem}</div>}
              </>
            ),
          },
          { title: t("common.updatedAt"), width: 180, render: (_, r) => dateTime(r.updated_at) },
          {
            title: t("common.actions"),
            width: 120,
            render: (_, r) => (
              <RowActions
                items={
                  r.category.manage
                    ? [{ key: "edit", label: t("common.edit"), primary: true, onClick: () => open(r) }, ...actions(r, { full, versions: () => setVersions(r.rule_uuid) })]
                    : [
                        { key: "view", label: t("common.view"), primary: true, onClick: () => open(r) },
                        r.state !== "draft" && { key: "versions", label: t("version.title"), onClick: () => setVersions(r.rule_uuid) },
                      ]
                }
              />
            ),
          },
        ]}
      />
      {versions && <VersionsDrawer id={versions} onClose={() => setVersions(null)} />}
    </>
  );
}
