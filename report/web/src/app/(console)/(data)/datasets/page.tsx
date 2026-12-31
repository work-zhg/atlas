"use client";

import { DataTable, date, Icon, ListToolbar, NameCell, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Select, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ORIGIN, sourceText, VisibilityTag } from "@/components/DatasetTag";
import { useDatasetActions } from "@/components/useDatasetActions";
import { t } from "@/i18n";
import { useDatasets, useMe } from "@/lib/hooks";
import { useNewDatasetHint } from "@/lib/places";
import type { DatasetBrief, Origin, Visibility } from "@/lib/types";

export default function DatasetsPage() {
  const { data: me } = useMe();
  const router = useRouter();
  const actions = useDatasetActions();
  const [typed, setTyped] = useState("");
  const [origin, setOrigin] = useState<Origin>();
  const [visibility, setVisibility] = useState<Visibility>();
  const q = useDebounced(typed.trim(), 300);
  const paging = usePaging(JSON.stringify([origin, visibility, q]));
  const list = useDatasets({ origin, visibility, q, sort: "updated", page: paging.page });
  const hint = useNewDatasetHint();
  const origins = (["view", "own", "metrics"] as const).filter((o) => o !== "metrics" || me?.platform);
  return (
    <>
      <PageHead
        title={t("dataset.title")}
        extra={
          <Button type="primary" icon={<Icon name="plus" size={14} />} disabled={!!hint} title={hint} onClick={() => router.push("/datasets/new")}>
            {t("dataset.new")}
          </Button>
        }
      />
      <ListToolbar>
        <SearchInput value={typed} onChange={setTyped} placeholder={t("dataset.search")} />
        <Select<Origin>
          allowClear
          value={origin}
          onChange={setOrigin}
          placeholder={t("origin.all")}
          aria-label={t("dataset.source")}
          popupMatchSelectWidth={false}
          style={{ minWidth: 140 }}
          options={origins.map((value) => ({ value, label: ORIGIN[value] }))}
        />
        <Select<Visibility>
          allowClear
          value={visibility}
          onChange={setVisibility}
          placeholder={t("dataset.allVisibility")}
          aria-label={t("common.visibility")}
          popupMatchSelectWidth={false}
          style={{ minWidth: 140 }}
          options={[
            { value: "public", label: t("dataset.public") },
            { value: "private", label: t("dataset.private") },
          ]}
        />
      </ListToolbar>
      <DataTable<DatasetBrief>
        rowKey="dataset_uuid"
        loading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        dataSource={list.data?.items}
        pagination={paging.pagination(list.data?.total)}
        empty={q || origin || visibility ? t("dataset.noMatch") : t("dataset.none")}
        onOpen={(d) => router.push(`/datasets/${d.dataset_uuid}`)}
        scroll={{ x: "max-content" }}
        columns={[
          { title: t("dataset.one"), minWidth: 220, render: (_, d) => <NameCell name={d.name} sub={d.description || undefined} tags={d.preset && <Tag>{t("common.builtIn")}</Tag>} /> },
          { title: t("dataset.source"), minWidth: 160, render: (_, d) => sourceText(d) },
          { title: t("common.visibility"), width: 110, render: (_, d) => <VisibilityTag {...d} /> },
          { title: t("dataset.createdBy"), width: 120, dataIndex: "owner_name" },
          { title: t("common.updatedAt"), width: 120, render: (_, d) => date(d.updated_at) },
          {
            title: t("common.actions"),
            width: 120,
            render: (_, d) => (
              <RowActions
                items={[{ key: "edit", label: t("common.edit"), primary: true, disabled: !!d.locked, hint: d.locked ?? undefined, onClick: () => router.push(`/datasets/${d.dataset_uuid}/edit`) }, ...actions(d)]}
              />
            ),
          },
        ]}
      />
    </>
  );
}
