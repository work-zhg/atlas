"use client";

import type { RuleVersionOut } from "@atlas/api-types/monitoring";
import { DataTable, dateTime, ErrorBox, RowActions, usePaging } from "@atlas/ui";
import { App, Drawer, Tag } from "antd";

import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { api } from "@/lib/api";
import { useRule, useVersions } from "@/lib/hooks";

export function VersionsDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { modal } = App.useApp();
  const act = useAct();
  const paging = usePaging();
  const rule = useRule(id);
  const { data, error, isLoading, refetch } = useVersions(id, paging.page);
  const hint = rule.data && !rule.data.category.manage ? t("common.noEditAccess") : undefined;

  const rollBack = ({ version }: RuleVersionOut, revision: number) =>
    modal.confirm({
      title: t("version.confirm", { version }),
      content: rule.data?.dirty ? t("version.losesDraft") : t("version.effect"),
      okText: t("version.rollBack"),
      onOk: () => act(() => api.post(`/rules/${id}/rollback`, { version, revision }), t("version.done")),
    });

  return (
    <Drawer open width={680} title={t("version.title")} onClose={onClose}>
      {rule.isLoadingError && <ErrorBox error={rule.error} onRetry={() => void rule.refetch()} />}
      <DataTable<RuleVersionOut>
        inset
        rowKey="version"
        dataSource={data?.data}
        loading={isLoading}
        error={error}
        onRetry={() => void refetch()}
        empty={t("version.none")}
        pagination={paging.pagination(data?.total)}
        columns={[
          { title: t("common.version"), width: 80, render: (_, v) => t("version.number", { version: v.version }) },
          { title: t("version.changes"), dataIndex: "changes" },
          { title: t("version.author"), width: 100, dataIndex: "author" },
          { title: t("common.time"), width: 170, render: (_, v) => dateTime(v.created_at) },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, v) =>
              v.version === rule.data?.live_version ? (
                <Tag>{t("version.current")}</Tag>
              ) : (
                <RowActions
                  items={[
                    {
                      key: "back",
                      label: t("version.rollBack"),
                      primary: true,
                      disabled: !rule.data || !!hint,
                      hint,
                      onClick: () => rule.data && void rollBack(v, rule.data.revision),
                    },
                  ]}
                />
              ),
          },
        ]}
      />
    </Drawer>
  );
}
