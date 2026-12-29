"use client";

import { KindTag } from "@atlas/mcp-forms-ui";
import { NO_WRITE } from "@atlas/ops-ui";
import { DataTable, errorText, Icon, NameCell, RowActions } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Drawer, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { agent, KEY, type McpService, type McpServiceDraft, SAVED, useCan, useMcp } from "./api";
import { McpServiceDrawer } from "./McpServiceDrawer";

const NEW = -1;

export function McpDrawer({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const can = useCan("atlas");
  const hint = can.write ? undefined : NO_WRITE;
  const q = useMcp();
  const services = q.data?.services ?? [];
  const [editing, setEditing] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);

  async function save(next: (McpService | McpServiceDraft)[]) {
    setBusy(true);
    try {
      const body = next.map((s) => ({ ...s, secret_tail: undefined }));
      qc.setQueryData(KEY.mcp, await agent.put("/tenant-setup/mcp-services", { services: body }));
      message.success(SAVED);
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return (
    <Drawer
      open
      title={t("template.mcp")}
      width={900}
      onClose={onClose}
      extra={
        <Button icon={<Icon name="plus" size={14} />} disabled={!can.write || !q.data} title={hint} onClick={() => setEditing(NEW)}>
          {t("mcp.addService")}
        </Button>
      }
    >
      <DataTable<McpService>
        inset
        rowKey="name"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={services}
        empty={t("mcp.none")}
        columns={[
          { title: t("mcp.service"), minWidth: 180, render: (_, s) => <NameCell name={s.display_name || s.name} sub={s.name} mono /> },
          { title: t("mcp.kind"), width: 110, render: (_, s) => <KindTag kind={s.kind} /> },
          { title: t("common.visibility"), width: 90, render: (_, s) => (s.visibility === "public" ? <Tag color="success">{t("mcp.public")}</Tag> : <Tag>{t("mcp.private")}</Tag>) },
          {
            title: t("agent.tools"),
            minWidth: 160,
            render: (_, s) => (s.kind === "mcp" ? t("common.all") : (s.tools.length ? s.tools.map((t) => t.name) : s.selected).join(t("common.listSeparator")) || "—"),
          },
          { title: t("common.key"), width: 90, render: (_, s) => s.secret_tail || "—" },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, s, i) => (
              <RowActions
                items={[
                  { key: "edit", label: t("common.edit"), primary: true, disabled: !can.write, hint, onClick: () => setEditing(i) },
                  {
                    key: "remove",
                    label: t("common.remove"),
                    danger: true,
                    disabled: !can.write,
                    hint,
                    onClick: () =>
                      modal.confirm({
                        title: t("models.confirmRemove", { name: s.display_name || s.name }),
                        content: t("template.existingUnaffected"),
                        okText: t("common.remove"),
                        okButtonProps: { danger: true },
                        onOk: () => save(services.filter((_s, j) => j !== i)),
                      }),
                  },
                ]}
              />
            ),
          },
        ]}
      />
      {editing !== null && (
        <McpServiceDrawer
          initial={services[editing] ?? null}
          taken={services.filter((_s, i) => i !== editing).map((s) => s.name)}
          busy={busy}
          onCancel={() => setEditing(null)}
          onSave={(svc) =>
            void save(editing === NEW ? [...services, svc] : services.map((s, i) => (i === editing ? svc : s))).then((ok) => ok && setEditing(null))
          }
        />
      )}
    </Drawer>
  );
}
