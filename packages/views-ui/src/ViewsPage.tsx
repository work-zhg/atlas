"use client";

import { DataTable, dateTime, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { Select, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { type DataView, useViews } from "./api";
import { t } from "./i18n";
import { KIND } from "./labels";
import styles from "./query.module.css";
import { matches } from "./views";

const LEVEL: Record<DataView["level"], { label: string; color: string }> = {
  OWNER: { label: "Owner", color: "processing" },
  WRITE: { label: t("common.readWrite"), color: "success" },
  READ: { label: t("common.readOnly"), color: "success" },
  NONE: { label: t("common.noPermission"), color: "default" },
};

export interface CreateFromView {
  label: string;
  run: (view: string) => void;
  hint?: string;
}

export interface ViewsPageProps {
  endpoint: string;
  platform: boolean;
  create: CreateFromView;
}

export const refusal = (view: DataView) => (view.readable ? undefined : t("view.noDataAccess"));

export function ViewsPage({ endpoint, platform, create }: ViewsPageProps) {
  const router = useRouter();
  const { data, error, isLoading, refetch } = useViews(endpoint);
  const [typed, setTyped] = useState("");
  const [kind, setKind] = useState<DataView["kind"]>();
  const words = typed.trim();
  const rows = data?.data.filter((v) => (!kind || v.kind === kind) && matches(v, words));
  const open = (view: DataView) => router.push(`/views/${view.name}`);

  return (
    <>
      <PageHead title={t("view.list")} />
      <ListToolbar>
        <SearchInput value={typed} onChange={setTyped} placeholder={t("view.search")} />
        {platform && (
          <Select<DataView["kind"]>
            allowClear
            value={kind}
            onChange={setKind}
            placeholder={t("common.allTypes")}
            aria-label={t("common.type")}
            popupMatchSelectWidth={false}
            style={{ minWidth: 130 }}
            options={(["tenant", "platform"] as const).map((value) => ({ value, label: KIND[value] }))}
          />
        )}
      </ListToolbar>
      <DataTable<DataView>
        rowKey="name"
        dataSource={rows}
        loading={isLoading}
        error={error}
        onRetry={() => void refetch()}
        empty={words || kind ? t("view.noMatch") : t("view.none")}
        pagination={LOCAL_PAGING}
        onOpen={open}
        scroll={{ x: "max-content" }}
        columns={[
          { title: t("view.one"), minWidth: 200, render: (_, v) => <NameCell name={v.title} sub={v.name} mono /> },
          ...(platform ? [{ title: t("common.type"), width: 110, render: (_: unknown, v: DataView) => KIND[v.kind] }] : []),
          { title: t("common.content"), minWidth: 260, render: (_, v) => <span className={styles.about}>{v.about}</span> },
          { title: t("view.access"), width: 110, render: (_, v) => <Tag color={LEVEL[v.level].color}>{LEVEL[v.level].label}</Tag> },
          {
            title: t("view.dataUntil"),
            width: 180,
            render: (_, v) => (
              <>
                {dateTime(v.data_until)}
                {v.late && (
                  <div>
                    <Tag color="warning">{t("view.late")}</Tag>
                  </div>
                )}
              </>
            ),
          },
          {
            title: t("common.actions"),
            width: 160,
            render: (_, v) => (
              <RowActions
                items={[
                  { key: "preview", label: t("common.preview"), primary: true, disabled: !v.readable, hint: refusal(v), onClick: () => open(v) },
                  { key: "create", label: create.label, primary: true, disabled: !v.readable || !!create.hint, hint: refusal(v) ?? create.hint, onClick: () => create.run(v.name) },
                ]}
              />
            ),
          },
        ]}
      />
    </>
  );
}
