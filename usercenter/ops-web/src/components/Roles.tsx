"use client";

import type { OpsRoleCreate } from "@atlas/api-types/usercenter";
import { type AppInfo, NO_WRITE, uc } from "@atlas/ops-ui";
import { DataTable, errorText, Icon, ListToolbar, LOCAL_PAGING, NameCell, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Button, Switch, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { english } from "@/lib/names";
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
        title: t("role.confirmDelete", { name: r.name }),
        content: t("role.deleteEffect", { grants: impact.grants, positions: impact.positions }),
        okText: t("common.delete"),
        okButtonProps: { danger: true },
        onOk: () => act(() => uc.del(`/roles/${r.id}`), t("common.deleted"), [key]),
      });
    } catch (e) {
      message.error(errorText(e));
    }
  }

  const mark = (r: RoleInfo, on: boolean) =>
    modal.confirm({
      title: on ? t("role.confirmAdmin", { name: r.name }) : t("role.confirmNotAdmin", { name: r.name }),
      content: on ? t("role.adminEffect") : t("role.notAdminEffect"),
      okText: t("common.ok"),
      onOk: () => act(() => uc.patch(`/apps/${app.id}`, { tenant_admin_role_id: on ? r.id : null }), t("common.saved"), [["app", app.id], ["apps"]]),
    });

  return (
    <>
      {admin && (
        <ListToolbar
          extra={
            <Button icon={<Icon name="plus" />} onClick={() => setCreating(true)}>
              {t("role.new")}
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
        empty={t("role.none")}
        onOpen={(r) => setOpen(r.id)}
        columns={[
          { title: t("common.role"), minWidth: 200, render: (_, r) => <NameCell name={r.name} sub={r.code} mono /> },
          { title: t("common.description"), minWidth: 220, render: (_, r) => r.description || "—" },
          { title: t("role.whoCanAssign"), width: 130, render: (_, r) => (r.system_only ? <Tag>{t("role.systemOnly")}</Tag> : t("role.everyOrg")) },
          {
            title: t("role.autoGrant"),
            width: 150,
            render: (_, r) =>
              r.id === app.tenant_admin_role_id ? <Tag color="gold">{t("role.orgAdmin")}</Tag> : r.shared ? <Tag color="processing">{t("menu.everyone")}</Tag> : "—",
          },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, r) => {
              const editable = admin && !r.is_builtin;
              const marked = r.id === app.tenant_admin_role_id;
              return (
                <RowActions
                  items={[
                    { key: "edit", label: editable ? t("common.edit") : t("common.view"), primary: true, onClick: () => setOpen(r.id) },
                    canMark && (marked || !r.system_only) && {
                      key: "mark",
                      label: marked ? t("role.unsetAdmin") : t("role.setAdmin"),
                      onClick: () => mark(r, !marked),
                    },
                    editable && { key: "remove", label: t("common.delete"), danger: true, onClick: () => void remove(r) },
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
          hint={role.is_builtin ? t("role.systemFixed") : NO_WRITE}
          onClose={() => setOpen(null)}
        />
      )}
      {creating && (
        <FieldsDrawer<OpsRoleCreate>
          title={t("role.new")}
          fields={[
            { name: "name", label: t("field.name"), required: true },
            { name: english("name"), label: t("field.nameEnglish"), placeholder: t("field.englishHint") },
            { name: "code", label: t("field.code"), required: true, placeholder: t("role.codeExample"), tooltip: t("common.cantChangeLater") },
            { name: "description", label: t("field.description"), textarea: true },
            { name: english("description"), label: t("field.descriptionEnglish"), textarea: true },
            { name: "system_only", label: t("role.systemOnly"), tooltip: t("role.systemOnlyHint"), valueProp: "checked", input: <Switch /> },
          ]}
          onClose={() => setCreating(false)}
          onSubmit={(v) => act(async () => setOpen((await uc.post(`/apps/${app.id}/roles`, v)).id), t("field.created"), [key])}
        />
      )}
    </>
  );
}
