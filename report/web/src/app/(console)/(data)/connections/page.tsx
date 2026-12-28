"use client";

import { DataTable, Icon, LOCAL_PAGING, NameCell, PageHead, RowActions, errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Result, Spin } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { ConnectionDrawer, ConnectionStatus } from "@/components/ConnectionDrawer";
import { ConnectionForm } from "@/components/ConnectionForm";
import { NewDatasetWizard } from "@/components/NewDatasetWizard";
import { api } from "@/lib/api";
import { useConnections, useMe } from "@/lib/hooks";
import type { Connection } from "@/lib/types";

function NeedManager() {
  return (
    <>
      添加数据源要有「报表管理员」角色。企业管理员可以到<a href="/uc-ui/perm/roles">用户中心的「权限」→「角色」</a>
      里授权，也可以给自己加；其他人请联系企业管理员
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
  if (!me.manager) return <Result status="403" title="无访问权限" subTitle={<NeedManager />} />;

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
      title: `删除「${c.name}」？`,
      content: "仅删除连接信息，不影响数据库中的数据。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.del(`/connections/${c.conn_uuid}`);
          await qc.invalidateQueries({ queryKey: ["connections"] });
          message.success("已删除");
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  return (
    <>
      <PageHead
        title="数据源"
        extra={
          <Button type="primary" icon={<Icon name="plus" />} onClick={() => setEditing("new")}>
            新建数据源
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
        empty="暂无数据源"
        onOpen={(c) => open(c.conn_uuid)}
        columns={[
          { title: "数据源", minWidth: 220, render: (_, c) => <NameCell name={c.name} sub={c.description ?? undefined} /> },
          { title: "类型", width: 140, dataIndex: "kind_text" },
          { title: "来源", width: 120, render: (_, c) => (c.source === "provided" ? "平台提供" : "自建") },
          { title: "状态", width: 130, render: (_, c) => <ConnectionStatus conn={c} /> },
          {
            title: "操作",
            width: 170,
            render: (_, c) => (
              <RowActions
                items={[
                  c.status !== "revoked" && {
                    key: "test",
                    label: "测试连接",
                    primary: true,
                    loading: testing === c.conn_uuid,
                    onClick: () => void test(c),
                  },
                  c.source === "own" && { key: "edit", label: "编辑", onClick: () => setEditing(c) },
                  c.source === "own" && {
                    key: "delete",
                    label: "删除",
                    danger: true,
                    disabled: !!c.datasets,
                    hint: c.datasets ? "已被数据集使用，无法删除" : undefined,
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
