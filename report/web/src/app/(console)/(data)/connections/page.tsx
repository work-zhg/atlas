"use client";

import { DataTable, date, errorText, Icon, LOCAL_PAGING, NameCell, PageHead, RowActions } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Tag } from "antd";
import { useState } from "react";

import { ConnectionForm } from "@/components/ConnectionForm";
import styles from "@/components/data.module.css";
import { NeedRole } from "@/components/Refused";
import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { api } from "@/lib/api";
import { useConnections } from "@/lib/hooks";
import type { Connection } from "@/lib/types";

const STATUS: Record<Connection["status"], [string, string]> = {
  ok: [t("common.normal"), "success"],
  unreachable: [t("source.connectFailed"), "error"],
  auth_failed: [t("source.authFailed"), "error"],
};

export default function Page() {
  return (
    <NeedRole title={t("source.title")}>
      <Connections />
    </NeedRole>
  );
}

function Connections() {
  const { data, isLoading, error, refetch } = useConnections();
  const qc = useQueryClient();
  const act = useAct();
  const { message, modal } = App.useApp();
  const [editing, setEditing] = useState<Connection | "new" | null>(null);
  const [testing, setTesting] = useState<string | null>(null);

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
      content: c.datasets ? t("source.deleteUsed", { count: c.datasets }) : t("source.deleteUnused"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () => act(() => api.del(`/connections/${c.conn_uuid}`), t("common.deleted")),
    });

  return (
    <>
      <PageHead
        title={t("source.title")}
        extra={
          <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setEditing("new")}>
            {t("source.new")}
          </Button>
        }
      />
      <DataTable<Connection>
        rowKey="conn_uuid"
        loading={isLoading}
        error={error}
        onRetry={() => void refetch()}
        dataSource={data}
        pagination={LOCAL_PAGING}
        empty={t("source.none")}
        onOpen={setEditing}
        scroll={{ x: "max-content" }}
        columns={[
          {
            title: t("source.one"),
            minWidth: 200,
            render: (_, c) => (
              <NameCell
                name={c.name}
                sub={c.description ?? undefined}
                tags={
                  c.writable && (
                    <Tag color="warning" title={t("source.preferReadOnly")}>
                      {t("source.canWrite")}
                    </Tag>
                  )
                }
              />
            ),
          },
          { title: t("common.type"), width: 130, dataIndex: "kind_text" },
          { title: t("common.address"), minWidth: 200, render: (_, c) => <span className={styles.code}>{`${c.host}:${c.port}`}</span> },
          {
            title: t("common.status"),
            width: 130,
            render: (_, c) => (
              <Tag color={STATUS[c.status][1]} title={c.status_reason ?? undefined}>
                {STATUS[c.status][0]}
              </Tag>
            ),
          },
          { title: t("common.updatedAt"), width: 120, render: (_, c) => date(c.updated_at) },
          {
            title: t("common.actions"),
            width: 180,
            render: (_, c) => (
              <RowActions
                items={[
                  { key: "edit", label: t("common.edit"), primary: true, onClick: () => setEditing(c) },
                  { key: "test", label: t("common.testConnection"), primary: true, loading: testing === c.conn_uuid, onClick: () => void test(c) },
                  { key: "delete", label: t("common.delete"), danger: true, onClick: () => remove(c) },
                ]}
              />
            ),
          },
        ]}
      />
      {editing && <ConnectionForm conn={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}
