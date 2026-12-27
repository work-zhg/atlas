"use client";

import type { DataTypeCreate } from "@atlas/api-types/usercenter";
import { uc } from "@atlas/ops-ui";
import { DataTable, Icon, ListToolbar, LOCAL_PAGING, NameCell, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Button } from "antd";
import { useState } from "react";

import { useAct } from "@/lib/act";
import type { DataTypeInfo } from "@/lib/types";

import { FieldsDrawer } from "./FieldsDrawer";

export function DataTypes({ appId, editable, removable }: { appId: string; editable: boolean; removable: boolean }) {
  const act = useAct();
  const { modal } = App.useApp();
  const key = ["app-data-types", appId];
  const q = useQuery({ queryKey: key, queryFn: () => uc.get(`/apps/${appId}/data-types`) });
  const [edit, setEdit] = useState<DataTypeInfo | "new" | null>(null);

  return (
    <>
      {editable && (
        <ListToolbar
          extra={
            <Button icon={<Icon name="plus" />} onClick={() => setEdit("new")}>
              新建数据编码
            </Button>
          }
        />
      )}
      <DataTable<DataTypeInfo>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={q.data}
        pagination={LOCAL_PAGING}
        empty="暂无数据编码"
        columns={[
          { title: "数据编码", minWidth: 220, render: (_, d) => <NameCell name={d.name} sub={d.code} mono /> },
          { title: "描述", minWidth: 260, render: (_, d) => d.description || "—" },
          {
            title: "操作",
            width: 110,
            hidden: !editable,
            render: (_, d) => (
              <RowActions
                items={[
                  { key: "edit", label: "编辑", primary: true, onClick: () => setEdit(d) },
                  {
                    key: "remove",
                    label: "删除",
                    danger: true,
                    disabled: !removable || d.data_count > 0,
                    hint: !removable ? "平台自带的应用在用，不能删" : d.data_count > 0 ? "已有企业数据使用该编码，不可删除" : undefined,
                    onClick: () =>
                      modal.confirm({
                        title: `删除数据编码「${d.name}」？`,
                        content: "删除后不可恢复。",
                        okText: "删除",
                        okButtonProps: { danger: true },
                        onOk: () => act(() => uc.del(`/data-types/${d.id}`), "已删除", [key]),
                      }),
                  },
                ]}
              />
            ),
          },
        ]}
      />
      {edit && (
        <FieldsDrawer<DataTypeCreate>
          title={edit === "new" ? "新建数据编码" : "编辑数据编码"}
          initial={edit === "new" ? {} : edit}
          fields={[
            { name: "name", label: "名称", required: true },
            {
              name: "code",
              label: "编码",
              required: true,
              disabled: edit !== "new",
              placeholder: "例如：Contract",
              tooltip: "创建后不可修改，需与应用代码一致",
            },
            { name: "description", label: "描述", textarea: true },
          ]}
          onClose={() => setEdit(null)}
          onSubmit={(v) =>
            edit === "new"
              ? act(() => uc.post(`/apps/${appId}/data-types`, v), "已新建", [key])
              : act(() => uc.patch(`/data-types/${edit.id}`, { name: v.name, description: v.description }), "已保存", [key])
          }
        />
      )}
    </>
  );
}
