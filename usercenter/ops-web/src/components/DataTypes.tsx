"use client";

import type { DataTypeCreate } from "@atlas/api-types/usercenter";
import { uc } from "@atlas/ops-ui";
import { DataTable, Icon, ListToolbar, LOCAL_PAGING, NameCell, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Button, Select, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { editable as withNames, english } from "@/lib/names";
import type { DataTypeInfo } from "@/lib/types";

import { FieldsDrawer } from "./FieldsDrawer";

export function DataTypes({ appId, editable, removable }: { appId: string; editable: boolean; removable: boolean }) {
  const act = useAct();
  const { modal } = App.useApp();
  const key = ["app-data-types", appId];
  const q = useQuery({ queryKey: key, queryFn: () => uc.get(`/apps/${appId}/data-types`) });
  const apps = useQuery({ queryKey: ["apps"], queryFn: () => uc.get("/apps") });
  const others = (apps.data ?? []).flatMap((a) => (a.code && a.id !== appId ? [{ value: a.code, label: a.name }] : []));
  const called = (code: string) => others.find((o) => o.value === code)?.label ?? code;
  const [edit, setEdit] = useState<DataTypeInfo | "new" | null>(null);

  return (
    <>
      {editable && (
        <ListToolbar
          extra={
            <Button icon={<Icon name="plus" />} onClick={() => setEdit("new")}>
              {t("dataType.new")}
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
        empty={t("dataType.none")}
        columns={[
          { title: t("dataType.one"), minWidth: 220, render: (_, d) => <NameCell name={d.name} sub={d.code} mono /> },
          { title: t("common.description"), minWidth: 260, render: (_, d) => d.description || "—" },
          { title: t("dataType.readers"), minWidth: 160, render: (_, d) => (d.readers.length ? d.readers.map((c) => <Tag key={c}>{called(c)}</Tag>) : "—") },
          {
            title: t("common.actions"),
            width: 110,
            hidden: !editable,
            render: (_, d) => (
              <RowActions
                items={[
                  { key: "edit", label: t("common.edit"), primary: true, onClick: () => setEdit(d) },
                  {
                    key: "remove",
                    label: t("common.delete"),
                    danger: true,
                    disabled: !removable || d.data_count > 0,
                    hint: !removable ? t("dataType.usedByPlatform") : d.data_count > 0 ? t("dataType.inUse") : undefined,
                    onClick: () =>
                      modal.confirm({
                        title: t("dataType.confirmDelete", { name: d.name }),
                        content: t("dataType.cantUndo"),
                        okText: t("common.delete"),
                        okButtonProps: { danger: true },
                        onOk: () => act(() => uc.del(`/data-types/${d.id}`), t("common.deleted"), [key]),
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
          title={edit === "new" ? t("dataType.new") : t("dataType.edit")}
          initial={edit === "new" ? {} : withNames(edit)}
          fields={[
            { name: "name", label: t("field.name"), required: true },
            { name: english("name"), label: t("field.nameEnglish"), placeholder: t("field.englishHint") },
            {
              name: "code",
              label: t("field.code"),
              required: true,
              disabled: edit !== "new",
              placeholder: t("dataType.codeExample"),
              tooltip: t("dataType.codeRule"),
            },
            { name: "description", label: t("field.description"), textarea: true },
            { name: english("description"), label: t("field.descriptionEnglish"), textarea: true },
            { name: "readers", label: t("dataType.readers"), tooltip: t("dataType.readersHint"), input: <Select mode="multiple" options={others} optionFilterProp="label" /> },
          ]}
          onClose={() => setEdit(null)}
          onSubmit={(v) =>
            edit === "new"
              ? act(() => uc.post(`/apps/${appId}/data-types`, v), t("field.created"), [key])
              : act(() => uc.patch(`/data-types/${edit.id}`, { name: v.name, description: v.description, translations: v.translations, readers: v.readers }), t("common.saved"), [key])
          }
        />
      )}
    </>
  );
}
