"use client";

import type { RoleCreate } from "@atlas/api-types/usercenter";
import { type AppInfo, NO_WRITE, uc } from "@atlas/ops-ui";
import { DataTable, errorText, Icon, ListToolbar, LOCAL_PAGING, NameCell, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Button, Tag } from "antd";
import { useState } from "react";

import { useAct } from "@/lib/act";
import type { RoleInfo } from "@/lib/types";

import { FieldsDrawer } from "./FieldsDrawer";
import { RoleDrawer } from "./RoleDrawer";

export function Roles({ app, admin }: { app: AppInfo; admin: boolean }) {
  const act = useAct();
  const { message, modal } = App.useApp();
  const key = ["app-roles", app.id];
  const q = useQuery({ queryKey: key, queryFn: () => uc.get(`/apps/${app.id}/roles`) });
  const [creating, setCreating] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const role = q.data?.find((r) => r.id === open);
  const canMark = admin && !app.is_builtin;

  async function remove(r: RoleInfo) {
    try {
      const impact = await uc.del(`/roles/${r.id}`, { dry_run: true });
      modal.confirm({
        title: `删除内置角色「${r.name}」？`,
        content: `将同时删除各企业的 ${impact.grants} 条授权和 ${impact.positions} 个岗位的默认角色，且不可恢复。`,
        okText: "删除",
        okButtonProps: { danger: true },
        onOk: () => act(() => uc.del(`/roles/${r.id}`), "已删除", [key]),
      });
    } catch (e) {
      message.error(errorText(e));
    }
  }

  const mark = (r: RoleInfo, on: boolean) =>
    modal.confirm({
      title: on ? `将「${r.name}」设为企业管理员角色？` : `取消「${r.name}」的企业管理员角色？`,
      content: on ? "企业开通该应用时，将自动为企业管理员授予此角色，已开通的企业不受影响。" : "企业开通该应用时，不再为企业管理员授予此角色。",
      okText: "确定",
      onOk: () => act(() => uc.patch(`/apps/${app.id}`, { tenant_admin_role_id: on ? r.id : null }), "已保存", [["app", app.id], ["apps"]]),
    });

  return (
    <>
      {admin && (
        <ListToolbar
          extra={
            <Button icon={<Icon name="plus" />} onClick={() => setCreating(true)}>
              新建角色
            </Button>
          }
        />
      )}
      <DataTable<RoleInfo>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={q.data}
        pagination={LOCAL_PAGING}
        empty="暂无内置角色"
        onOpen={(r) => setOpen(r.id)}
        columns={[
          { title: "角色", minWidth: 200, render: (_, r) => <NameCell name={r.name} sub={r.code} mono /> },
          { title: "描述", minWidth: 220, render: (_, r) => r.description || "—" },
          {
            title: "自动授予",
            width: 150,
            render: (_, r) =>
              r.id === app.tenant_admin_role_id ? <Tag color="gold">企业管理员</Tag> : r.shared ? <Tag color="processing">全部用户</Tag> : "—",
          },
          {
            title: "操作",
            width: 110,
            render: (_, r) => {
              const editable = admin && !r.is_builtin;
              const marked = r.id === app.tenant_admin_role_id;
              return (
                <RowActions
                  items={[
                    { key: "edit", label: editable ? "编辑" : "查看", primary: true, onClick: () => setOpen(r.id) },
                    canMark && {
                      key: "mark",
                      label: marked ? "取消企业管理员角色" : "设为企业管理员角色",
                      onClick: () => mark(r, !marked),
                    },
                    editable && { key: "remove", label: "删除", danger: true, onClick: () => void remove(r) },
                  ]}
                />
              );
            },
          },
        ]}
      />
      {role && (
        <RoleDrawer
          appId={app.id}
          role={role}
          editable={admin && !role.is_builtin}
          hint={role.is_builtin ? "系统内置角色不可修改" : NO_WRITE}
          onClose={() => setOpen(null)}
        />
      )}
      {creating && (
        <FieldsDrawer<RoleCreate>
          title="新建角色"
          fields={[
            { name: "name", label: "名称", required: true },
            { name: "code", label: "编码", required: true, placeholder: "例如：CONTRACT_ADMIN", tooltip: "创建后不可修改" },
            { name: "description", label: "描述", textarea: true },
          ]}
          onClose={() => setCreating(false)}
          onSubmit={(v) => act(async () => setOpen((await uc.post(`/apps/${app.id}/roles`, v)).id), "已新建", [key])}
        />
      )}
    </>
  );
}
