"use client";

import type { MenuCreate } from "@atlas/api-types/usercenter";
import { uc } from "@atlas/ops-ui";
import { DataTable, errorText, Icon, ListToolbar, NameCell, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Button, Select, Switch, Tag } from "antd";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { editable as withNames, english } from "@/lib/names";
import type { MenuInfo } from "@/lib/types";

import { FieldsDrawer } from "./FieldsDrawer";

type MenuRow = MenuInfo & { children?: MenuRow[] };

function toTree(menus: MenuInfo[]): MenuRow[] {
  const kids = (parent: string | null): MenuRow[] =>
    menus
      .filter((m) => m.parent_id === parent)
      .map((m) => {
        const children = kids(m.id);
        return children.length ? { ...m, children } : m;
      });
  return kids(null);
}

export function Menus({ appId, editable }: { appId: string; editable: boolean }) {
  const act = useAct();
  const { message, modal } = App.useApp();
  const key = ["app-menus", appId];
  const q = useQuery({ queryKey: key, queryFn: () => uc.get(`/apps/${appId}/menus`) });
  const [edit, setEdit] = useState<MenuInfo | "new" | null>(null);
  const tree = useMemo(() => toTree(q.data ?? []), [q.data]);
  const dirs = (q.data ?? []).filter((m) => m.type === "dir");

  async function remove(m: MenuInfo) {
    try {
      const impact = await uc.del(`/menus/${m.id}`, { dry_run: true });
      modal.confirm({
        title: t("menu.confirmDelete", { name: m.name }),
        content: impact.roles.length ? t("menu.deleteFromRoles", { roles: impact.roles.join(t("common.listSeparator")) }) : t("dataType.cantUndo"),
        okText: t("common.delete"),
        okButtonProps: { danger: true },
        onOk: () => act(() => uc.del(`/menus/${m.id}`), t("common.deleted"), [key, ["role"]]),
      });
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <>
      {editable && (
        <ListToolbar
          extra={
            <Button icon={<Icon name="plus" />} onClick={() => setEdit("new")}>
              {t("menu.new")}
            </Button>
          }
        />
      )}
      <DataTable<MenuRow>
        key={tree.length ? "loaded" : "empty"}
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={tree}
        empty={t("menu.none")}
        expandable={{ defaultExpandAllRows: true, indentSize: 22 }}
        columns={[
          {
            title: t("app.menus"),
            minWidth: 240,
            render: (_, m) => (
              <span className="ops-row" style={{ display: "inline-flex" }}>
                {m.icon ? <span>{m.icon}</span> : <Icon name={m.type === "dir" ? "folder" : "file"} size={15} />}
                <NameCell name={m.name} sub={m.code} mono />
              </span>
            ),
          },
          { title: t("common.path"), minWidth: 180, render: (_, m) => <span className="ops-mono">{m.path ?? "—"}</span> },
          { title: t("common.visibility"), width: 130, render: (_, m) => (m.type === "dir" ? "—" : m.is_public ? <Tag color="success">{t("menu.everyone")}</Tag> : <Tag>{t("menu.byRole")}</Tag>) },
          {
            title: t("common.actions"),
            width: 110,
            hidden: !editable,
            render: (_, m) => (
              <RowActions
                items={[
                  { key: "edit", label: t("common.edit"), primary: true, onClick: () => setEdit(m) },
                  { key: "up", label: t("menu.moveUp"), onClick: () => void act(() => uc.post(`/menus/${m.id}/move-up`), t("menu.movedUp"), [key]) },
                  { key: "remove", label: t("common.delete"), danger: true, onClick: () => void remove(m) },
                ]}
              />
            ),
          },
        ]}
      />
      {edit && (
        <FieldsDrawer<MenuCreate>
          title={edit === "new" ? t("menu.new") : t("menu.edit")}
          initial={edit === "new" ? { type: "menu", is_public: false } : withNames(edit)}
          fields={[
            {
              name: "type",
              label: t("common.type"),
              input: (
                <Select
                  disabled={edit !== "new"}
                  options={[
                    { value: "menu", label: t("app.menus") },
                    { value: "dir", label: t("common.directory") },
                  ]}
                />
              ),
            },
            { name: "name", label: t("field.name"), required: true },
            { name: english("name"), label: t("field.nameEnglish"), placeholder: t("field.englishHint") },
            { name: "code", label: t("field.code"), required: true, disabled: edit !== "new", tooltip: t("dataType.codeRule") },
            { name: "path", label: t("common.path"), placeholder: t("menu.pathExample"), tooltip: t("menu.folderNoPath") },
            { name: "parent_id", label: t("menu.parent"), input: <Select allowClear placeholder={t("common.none")} options={dirs.map((d) => ({ value: d.id, label: d.name }))} /> },
            { name: "icon", label: t("menu.icon"), placeholder: t("menu.iconHint") },
            { name: "is_public", label: t("menu.visibleToAll"), input: <Switch /> },
          ]}
          onClose={() => setEdit(null)}
          onSubmit={(v) => {
            const { type, code, path, is_public, ...rest } = v;
            const body = { ...rest, parent_id: v.parent_id ?? null, ...(type === "menu" ? { path, is_public } : {}) };
            return edit === "new"
              ? act(() => uc.post(`/apps/${appId}/menus`, { type, code, ...body }), t("field.created"), [key])
              : act(() => uc.patch(`/menus/${edit.id}`, body), t("common.saved"), [key]);
          }}
        />
      )}
    </>
  );
}
