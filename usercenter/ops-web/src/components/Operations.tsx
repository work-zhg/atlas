"use client";

import type { OpCreate } from "@atlas/api-types/usercenter";
import { uc } from "@atlas/ops-ui";
import { DataTable, errorText, Icon, ListToolbar, LOCAL_PAGING, NameCell, RowActions, SearchInput } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Button, Tag } from "antd";
import { useState } from "react";

import { useAct } from "@/lib/act";
import type { OpInfo } from "@/lib/types";

import { FieldsDrawer } from "./FieldsDrawer";

export function Operations({ appId, editable, removable }: { appId: string; editable: boolean; removable: boolean }) {
  const act = useAct();
  const { message, modal } = App.useApp();
  const key = ["app-ops", appId];
  const q = useQuery({ queryKey: key, queryFn: () => uc.get(`/apps/${appId}/operations`) });
  const [edit, setEdit] = useState<OpInfo | "new" | null>(null);
  const [keyword, setKeyword] = useState("");
  const kw = keyword.trim();
  const rows = q.data?.filter((o) => !kw || o.code.includes(kw) || o.name.includes(kw) || o.module.includes(kw));

  async function remove(op: OpInfo) {
    try {
      const impact = await uc.del(`/operations/${op.id}`, { dry_run: true });
      modal.confirm({
        title: `删除操作码「${op.name}」？`,
        content: impact.roles.length
          ? `将同时从内置角色「${impact.roles.join("、")}」及企业自定义角色中移除。`
          : "将同时从企业自定义角色中移除。",
        okText: "删除",
        okButtonProps: { danger: true },
        onOk: () => act(() => uc.del(`/operations/${op.id}`), "已删除", [key, ["role"]]),
      });
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <>
      <ListToolbar
        extra={
          editable && (
            <Button icon={<Icon name="plus" />} onClick={() => setEdit("new")}>
              新建操作码
            </Button>
          )
        }
      >
        <SearchInput placeholder="搜索名称、编码、模块" value={keyword} onChange={setKeyword} />
      </ListToolbar>
      <DataTable<OpInfo>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={rows}
        pagination={LOCAL_PAGING}
        empty={kw ? "没有符合条件的操作码" : "暂无操作码"}
        columns={[
          { title: "操作码", minWidth: 220, render: (_, o) => <NameCell name={o.name} sub={o.code} mono /> },
          { title: "模块", width: 160, dataIndex: "module" },
          {
            title: "所属内置角色",
            minWidth: 220,
            render: (_, o) =>
              o.roles.length ? (
                <span className="ops-tags">
                  {o.roles.map((r) => (
                    <Tag key={r}>{r}</Tag>
                  ))}
                </span>
              ) : (
                "—"
              ),
          },
          {
            title: "操作",
            width: 110,
            hidden: !editable,
            render: (_, o) => (
              <RowActions
                items={[
                  { key: "edit", label: "编辑", primary: true, onClick: () => setEdit(o) },
                  {
                    key: "remove",
                    label: "删除",
                    danger: true,
                    disabled: !removable,
                    hint: removable ? undefined : "平台自带的应用在用，不能删",
                    onClick: () => void remove(o),
                  },
                ]}
              />
            ),
          },
        ]}
      />
      {edit && (
        <FieldsDrawer<OpCreate>
          title={edit === "new" ? "新建操作码" : "编辑操作码"}
          initial={edit === "new" ? {} : edit}
          fields={[
            { name: "name", label: "名称", required: true },
            {
              name: "code",
              label: "编码",
              required: true,
              disabled: edit !== "new",
              placeholder: "例如：contract:create",
              tooltip: "创建后不可修改，需与应用代码一致",
            },
            { name: "module", label: "模块", required: true },
          ]}
          onClose={() => setEdit(null)}
          onSubmit={(v) =>
            edit === "new"
              ? act(() => uc.post(`/apps/${appId}/operations`, v), "已新建", [key])
              : act(() => uc.patch(`/operations/${edit.id}`, { module: v.module, name: v.name }), "已保存", [key])
          }
        />
      )}
    </>
  );
}
