"use client";

import { KindTag } from "@atlas/mcp-forms-ui";
import { NO_WRITE } from "@atlas/ops-ui";
import { DataTable, errorText, Icon, NameCell, RowActions } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Drawer, Tag } from "antd";
import { useState } from "react";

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
      title="默认 MCP 服务"
      width={820}
      onClose={onClose}
      extra={
        <Button icon={<Icon name="plus" size={14} />} disabled={!can.write || !q.data} title={hint} onClick={() => setEditing(NEW)}>
          添加服务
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
        empty="暂无默认服务"
        columns={[
          { title: "服务", minWidth: 180, render: (_, s) => <NameCell name={s.display_name || s.name} sub={s.name} mono /> },
          { title: "接入方式", width: 110, render: (_, s) => <KindTag kind={s.kind} /> },
          { title: "可见范围", width: 90, render: (_, s) => (s.visibility === "public" ? <Tag color="success">公开</Tag> : <Tag>私有</Tag>) },
          {
            title: "工具",
            minWidth: 160,
            render: (_, s) => (s.kind === "mcp" ? "全部" : (s.tools.length ? s.tools.map((t) => t.name) : s.selected).join("、") || "—"),
          },
          { title: "密钥", width: 90, render: (_, s) => s.secret_tail || "—" },
          {
            title: "操作",
            width: 110,
            render: (_, s, i) => (
              <RowActions
                items={[
                  { key: "edit", label: "编辑", primary: true, disabled: !can.write, hint, onClick: () => setEditing(i) },
                  {
                    key: "remove",
                    label: "移除",
                    danger: true,
                    disabled: !can.write,
                    hint,
                    onClick: () =>
                      modal.confirm({
                        title: `移除「${s.display_name || s.name}」？`,
                        content: "已开通的企业不受影响。",
                        okText: "移除",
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
