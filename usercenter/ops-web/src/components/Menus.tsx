"use client";

import type { MenuCreate } from "@atlas/api-types/usercenter";
import { uc } from "@atlas/ops-ui";
import { DataTable, errorText, Icon, ListToolbar, NameCell, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Button, Select, Switch, Tag } from "antd";
import { useMemo, useState } from "react";

import { useAct } from "@/lib/act";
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
        title: `删除菜单「${m.name}」？`,
        content: impact.roles.length ? `将同时从内置角色「${impact.roles.join("、")}」中移除。` : "删除后不可恢复。",
        okText: "删除",
        okButtonProps: { danger: true },
        onOk: () => act(() => uc.del(`/menus/${m.id}`), "已删除", [key, ["role"]]),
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
              新建菜单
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
        empty="暂无菜单"
        expandable={{ defaultExpandAllRows: true, indentSize: 22 }}
        columns={[
          {
            title: "菜单",
            minWidth: 240,
            render: (_, m) => (
              <span className="ops-row" style={{ display: "inline-flex" }}>
                {m.icon ? <span>{m.icon}</span> : <Icon name={m.type === "dir" ? "folder" : "file"} size={15} />}
                <NameCell name={m.name} sub={m.code} mono />
              </span>
            ),
          },
          { title: "路径", minWidth: 180, render: (_, m) => <span className="ops-mono">{m.path ?? "—"}</span> },
          { title: "可见范围", width: 130, render: (_, m) => (m.type === "dir" ? "—" : m.is_public ? <Tag color="success">全部用户</Tag> : <Tag>按角色</Tag>) },
          {
            title: "操作",
            width: 110,
            hidden: !editable,
            render: (_, m) => (
              <RowActions
                items={[
                  { key: "edit", label: "编辑", primary: true, onClick: () => setEdit(m) },
                  { key: "up", label: "上移", onClick: () => void act(() => uc.post(`/menus/${m.id}/move-up`), "已上移", [key]) },
                  { key: "remove", label: "删除", danger: true, onClick: () => void remove(m) },
                ]}
              />
            ),
          },
        ]}
      />
      {edit && (
        <FieldsDrawer<MenuCreate>
          title={edit === "new" ? "新建菜单" : "编辑菜单"}
          initial={edit === "new" ? { type: "menu", is_public: false } : edit}
          fields={[
            {
              name: "type",
              label: "类型",
              input: (
                <Select
                  disabled={edit !== "new"}
                  options={[
                    { value: "menu", label: "菜单" },
                    { value: "dir", label: "目录" },
                  ]}
                />
              ),
            },
            { name: "name", label: "名称", required: true },
            { name: "code", label: "编码", required: true, disabled: edit !== "new", tooltip: "创建后不可修改，需与应用代码一致" },
            { name: "path", label: "路径", placeholder: "例如：/contracts", tooltip: "目录无需填写" },
            { name: "parent_id", label: "上级目录", input: <Select allowClear placeholder="无" options={dirs.map((d) => ({ value: d.id, label: d.name }))} /> },
            { name: "icon", label: "图标", placeholder: "输入一个 emoji" },
            { name: "is_public", label: "对全部用户可见", input: <Switch /> },
          ]}
          onClose={() => setEdit(null)}
          onSubmit={(v) => {
            const { type, code, path, is_public, ...rest } = v;
            const body = { ...rest, parent_id: v.parent_id ?? null, ...(type === "menu" ? { path, is_public } : {}) };
            return edit === "new"
              ? act(() => uc.post(`/apps/${appId}/menus`, { type, code, ...body }), "已新建", [key])
              : act(() => uc.patch(`/menus/${edit.id}`, body), "已保存", [key]);
          }}
        />
      )}
    </>
  );
}
