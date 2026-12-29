"use client";

import { DataTable, errorText, Icon, PageHead, RowActions } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, Modal, Space, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { GrantToModal } from "@/components/grantActions";
import { RoleChecks, usePositions } from "@/components/grantPickers";
import { api } from "@/lib/api";
import { useCan } from "@/lib/session";
import type { PositionRow } from "@/lib/types";

export default function PositionsPage() {
  const can = useCan();
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const list = usePositions();
  const [form, setForm] = useState<{ open: boolean; pos?: PositionRow | null }>({ open: false });
  const [grantTo, setGrantTo] = useState<PositionRow | null>(null);
  const del = useMutation({
    mutationFn: (id: string) => api.del(`/positions/${id}`),
    onSuccess: () => (qc.invalidateQueries({ queryKey: ["positions"] }), message.success(t("common.deleted"))),
    onError: (e) => message.error(errorText(e)),
  });
  return (
    <>
      <PageHead
        title={t("position.title")}
        sub={t("position.about")}
        extra={
          can("position:manage") && (
            <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setForm({ open: true, pos: null })}>
              {t("position.new")}
            </Button>
          )
        }
      />
      <DataTable<PositionRow>
        rowKey="id"
        loading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        dataSource={list.data ?? []}
        empty={t("position.none")}
        columns={[
          {
            title: t("position.one"),
            render: (_, p) => (
              <>
                <b>{p.name}</b>
                <div className="uc-sub uc-mono">{p.code}</div>
              </>
            ),
          },
          {
            title: t("position.defaultRoles"),
            render: (_, p) =>
              p.roles.length ? (
                <Space size={[4, 4]} wrap>
                  {p.roles.map((r) => (
                    <Tag key={r.id} color="purple" style={{ marginInlineEnd: 0 }}>
                      {r.app} · {r.name}
                    </Tag>
                  ))}
                </Space>
              ) : (
                <span className="uc-muted">{t("common.none")}</span>
              ),
          },
          {
            title: t("position.grantedTo"),
            minWidth: 200,
            render: (_, p) =>
              p.grants.length ? (
                <span>
                  {p.grants
                    .slice(0, 2)
                    .map((g) => `${g.subject.name}${g.include_sub ? t("grant.withChildren") : ""}`)
                    .join(t("common.listSeparator"))}
                  {p.grants.length > 2 && <span className="uc-muted"> {t("position.andMore", { count: p.grants.length })}</span>}
                </span>
              ) : (
                <span className="uc-muted">{t("position.notGranted")}</span>
              ),
          },
          { title: t("position.holders"), render: (_, p) => <span className="uc-nw">{t("position.holderCount", { count: p.holders })}</span> },
          {
            title: "",
            align: "right",
            render: (_, p) => (
              <RowActions
                items={[
                  can("grant:manage") && { key: "grant", label: t("grant.grant"), primary: true, onClick: () => setGrantTo(p) },
                  can("position:manage") && { key: "edit", label: t("common.edit"), primary: true, onClick: () => setForm({ open: true, pos: p }) },
                  can("position:manage") && {
                    key: "del",
                    danger: true,
                    icon: <Icon name="trash" size={14} />,
                    label: t("common.delete"),
                    onClick: () =>
                      modal.confirm({
                        title: t("position.deleteTitle", { name: p.name }),
                        content: t("position.deleteEffect", { count: p.holders }),
                        okText: t("common.delete"),
                        okButtonProps: { danger: true },
                        onOk: () => del.mutateAsync(p.id),
                      }),
                  },
                ]}
              />
            ),
          },
        ]}
      />
      {form.open && <PositionForm pos={form.pos ?? null} onClose={() => setForm({ open: false })} />}
      {grantTo && <GrantToModal kind="position" target={grantTo} onClose={() => setGrantTo(null)} />}
    </>
  );
}

function PositionForm({ pos, onClose }: { pos: PositionRow | null; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [roles, setRoles] = useState<string[]>(pos?.roles.map((r) => r.id) ?? []);
  const [form] = Form.useForm();
  async function submit(v: { code: string; name: string }) {
    try {
      if (pos) await api.patch(`/positions/${pos.id}`, { name: v.name, role_ids: roles, version: pos.version });
      else await api.post("/positions", { code: v.code, name: v.name, role_ids: roles });
      qc.invalidateQueries({ queryKey: ["positions"] });
      message.success(t("position.saved"));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }
  return (
    <Modal open title={pos ? t("position.editTitle", { name: pos.name }) : t("position.new")} onCancel={onClose} onOk={() => form.submit()} okText={t("common.save")} width={620}>
      <Form form={form} layout="vertical" onFinish={submit} initialValues={pos ? { name: pos.name, code: pos.code } : {}}>
        <div className="uc-two">
          <Form.Item name="name" label={t("position.name")} rules={[{ required: true }]}>
            <Input maxLength={32} />
          </Form.Item>
          <Form.Item name="code" label={t("position.code")} rules={[{ required: true, pattern: /^[A-Z][A-Z0-9_]{1,31}$/, message: t("position.codeRule") }]}>
            <Input disabled={!!pos} placeholder={t("position.codeExample")} />
          </Form.Item>
        </div>
        <div style={{ fontWeight: 600, marginBottom: 2 }}>{t("position.defaultRoles")}</div>
        <div className="uc-sub" style={{ marginBottom: 8 }}>
          {t("position.rolesNote")}
        </div>
        <RoleChecks value={roles} onChange={setRoles} />
      </Form>
    </Modal>
  );
}
