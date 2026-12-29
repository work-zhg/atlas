"use client";

import { DataTable, Icon, LOCAL_PAGING, NameCell, PageHead, Rich, RowActions, errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Result, Spin } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { t } from "@/i18n";
import { ConnectionDrawer, ConnectionStatus } from "@/components/ConnectionDrawer";
import { ConnectionForm } from "@/components/ConnectionForm";
import { NewDatasetWizard } from "@/components/NewDatasetWizard";
import { api } from "@/lib/api";
import { useConnections, useMe } from "@/lib/hooks";
import type { Connection } from "@/lib/types";

function NeedManager() {
  return (
    <>
      <Rich>{t.rich("source.needRole", { a: (said) => <a href="/uc-ui/perm/roles">{said}</a> })}</Rich>
    </>
  );
}

export default function Page() {
  return (
    <Suspense>
      <ConnectionsPage />
    </Suspense>
  );
}

function ConnectionsPage() {
  const { data: me } = useMe();
  const { data: conns, isLoading, error, refetch } = useConnections(!!me?.manager);
  const qc = useQueryClient();
  const router = useRouter();
  const opened = useSearchParams().get("conn");
  const { message, modal } = App.useApp();
  const [editing, setEditing] = useState<Connection | "new" | null>(null);
  const [dataset, setDataset] = useState<{ conn: string; table?: string } | null>(null);
  const [testing, setTesting] = useState<string | null>(null);
  const cur = conns?.find((c) => c.conn_uuid === opened);

  if (!me) return <Spin style={{ margin: 40 }} />;
  if (!me.manager) return <Result status="403" title={t("common.noAccess")} subTitle={<NeedManager />} />;

  const open = (id: string) => router.replace(`/connections?conn=${id}`, { scroll: false });
  const close = () => router.replace("/connections", { scroll: false });

  const test = async (c: Connection) => {
    setTesting(c.conn_uuid);
    try {
      const r = await api.post(`/connections/${c.conn_uuid}/test`, null);
      if (r.ok) message.success(r.message);
      else message.error(r.message);
      await qc.invalidateQueries({ queryKey: ["connections"] });
      await qc.invalidateQueries({ queryKey: ["tables", c.conn_uuid] });
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setTesting(null);
    }
  };

  const remove = (c: Connection) =>
    modal.confirm({
      title: t("common.confirmDelete", { name: c.name }),
      content: t("source.deleteEffect"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.del(`/connections/${c.conn_uuid}`);
          await qc.invalidateQueries({ queryKey: ["connections"] });
          message.success(t("common.deleted"));
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  return (
    <>
      <PageHead
        title={t("source.title")}
        extra={
          <Button type="primary" icon={<Icon name="plus" />} onClick={() => setEditing("new")}>
            {t("source.new")}
          </Button>
        }
      />
      <DataTable<Connection>
        rowKey="conn_uuid"
        loading={isLoading}
        error={error}
        onRetry={() => void refetch()}
        dataSource={conns}
        pagination={LOCAL_PAGING}
        empty={t("source.none")}
        onOpen={(c) => open(c.conn_uuid)}
        columns={[
          { title: t("source.one"), minWidth: 220, render: (_, c) => <NameCell name={c.name} sub={c.description ?? undefined} /> },
          { title: t("common.type"), width: 140, dataIndex: "kind_text" },
          { title: t("common.source"), width: 120, render: (_, c) => (c.source === "provided" ? t("source.platform") : t("source.own")) },
          { title: t("common.status"), width: 130, render: (_, c) => <ConnectionStatus conn={c} /> },
          {
            title: t("common.actions"),
            width: 170,
            render: (_, c) => (
              <RowActions
                items={[
                  c.status !== "revoked" && {
                    key: "test",
                    label: t("common.testConnection"),
                    primary: true,
                    loading: testing === c.conn_uuid,
                    onClick: () => void test(c),
                  },
                  c.source === "own" && { key: "edit", label: t("common.edit"), onClick: () => setEditing(c) },
                  c.source === "own" && {
                    key: "delete",
                    label: t("common.delete"),
                    danger: true,
                    disabled: !!c.datasets,
                    hint: c.datasets ? t("source.inUse") : undefined,
                    onClick: () => remove(c),
                  },
                ]}
              />
            ),
          },
        ]}
      />
      {cur && <ConnectionDrawer conn={cur} onClose={close} onNewDataset={(table) => setDataset({ conn: cur.conn_uuid, table })} />}
      {editing && <ConnectionForm conn={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      <NewDatasetWizard open={dataset !== null} conn={dataset?.conn} table={dataset?.table} onClose={() => setDataset(null)} />
    </>
  );
}
