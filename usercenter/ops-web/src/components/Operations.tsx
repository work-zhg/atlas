"use client";

import type { OpCreate } from "@atlas/api-types/usercenter";
import { uc } from "@atlas/ops-ui";
import { DataTable, errorText, Icon, ListToolbar, LOCAL_PAGING, NameCell, RowActions, SearchInput } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Button, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { editable as withNames, english } from "@/lib/names";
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
        title: t("operation.confirmDelete", { name: op.name }),
        content: impact.roles.length
          ? t("operation.deleteFromRoles", { roles: impact.roles.join(t("common.listSeparator")) })
          : t("operation.deleteFromCustom"),
        okText: t("common.delete"),
        okButtonProps: { danger: true },
        onOk: () => act(() => uc.del(`/operations/${op.id}`), t("common.deleted"), [key, ["role"]]),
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
              {t("operation.new")}
            </Button>
          )
        }
      >
        <SearchInput placeholder={t("operation.search")} value={keyword} onChange={setKeyword} />
      </ListToolbar>
      <DataTable<OpInfo>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={rows}
        pagination={LOCAL_PAGING}
        empty={kw ? t("operation.noMatch") : t("operation.none")}
        columns={[
          { title: t("operation.one"), minWidth: 220, render: (_, o) => <NameCell name={o.name} sub={o.code} mono /> },
          { title: t("operation.module"), width: 160, dataIndex: "module" },
          {
            title: t("operation.builtInRoles"),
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
            title: t("common.actions"),
            width: 110,
            hidden: !editable,
            render: (_, o) => (
              <RowActions
                items={[
                  { key: "edit", label: t("common.edit"), primary: true, onClick: () => setEdit(o) },
                  {
                    key: "remove",
                    label: t("common.delete"),
                    danger: true,
                    disabled: !removable,
                    hint: removable ? undefined : t("dataType.usedByPlatform"),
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
          title={edit === "new" ? t("operation.new") : t("operation.edit")}
          initial={edit === "new" ? {} : withNames(edit)}
          fields={[
            { name: "name", label: t("field.name"), required: true },
            { name: english("name"), label: t("field.nameEnglish"), placeholder: t("field.englishHint") },
            {
              name: "code",
              label: t("field.code"),
              required: true,
              disabled: edit !== "new",
              placeholder: t("operation.codeExample"),
              tooltip: t("dataType.codeRule"),
            },
            { name: "module", label: t("operation.moduleName"), required: true },
            { name: english("module"), label: t("operation.moduleEnglish"), placeholder: t("field.englishHint") },
          ]}
          onClose={() => setEdit(null)}
          onSubmit={(v) =>
            edit === "new"
              ? act(() => uc.post(`/apps/${appId}/operations`, v), t("field.created"), [key])
              : act(() => uc.patch(`/operations/${edit.id}`, { module: v.module, name: v.name, translations: v.translations }), t("common.saved"), [key])
          }
        />
      )}
    </>
  );
}
