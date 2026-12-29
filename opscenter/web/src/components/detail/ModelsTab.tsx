"use client";

import type { AdoptionSource, LimitIO, MarketModelOut, paths as ModelGateway } from "@atlas/api-types/modelgateway";
import { dateTime, NO_WRITE, opsOf, useAccess } from "@atlas/ops-ui";
import { DataTable, errorText, Icon, ListToolbar, NameCell, RowActions } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, InputNumber, Modal, Select, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";

const market = opsOf<ModelGateway>("modelgateway");

const SOURCE: Record<AdoptionSource, string> = {
  OPEN_DEFAULT: t("template.title"),
  TENANT: t("models.byOrg"),
  OPS_OFFER: t("models.byOps"),
  MIGRATED: t("models.migrated"),
};

const limitText = (l: LimitIO) =>
  [l.rpm && t("models.rpm", { rpm: l.rpm }), l.concurrency && t("models.concurrency", { concurrency: l.concurrency })].filter(Boolean).join(t("models.join")) || t("common.unlimited");

export function ModelsTab({ tenantId, open }: { tenantId: string; open: boolean }) {
  const acc = useAccess();
  const admin = open && acc.write(acc.moduleOf("modelgateway"));
  const hint = admin ? undefined : NO_WRITE;
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const key = ["tenant-market", tenantId];
  const q = useQuery({ queryKey: key, queryFn: () => market.get(`/market/tenants/${tenantId}/adoptions`) });
  const [limiting, setLimiting] = useState<MarketModelOut | null>(null);
  const [adding, setAdding] = useState(false);

  async function act(fn: () => Promise<unknown>, ok: string) {
    try {
      await fn();
      message.success(ok);
      await qc.invalidateQueries({ queryKey: key });
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    }
  }

  const remove = (m: MarketModelOut) =>
    modal.confirm({
      title: t("models.confirmRemove", { name: m.display_name }),
      content: t("models.removeEffect"),
      okText: t("common.remove"),
      okButtonProps: { danger: true },
      onOk: () => act(() => market.del(`/market/tenants/${tenantId}/adoptions/${m.adoption!.id}`), t("common.removed")),
    });

  return (
    <>
      <ListToolbar
        extra={
          <Button icon={<Icon name="plus" size={14} />} disabled={!admin} title={hint} onClick={() => setAdding(true)}>
            {t("models.add")}
          </Button>
        }
      />
      <DataTable<MarketModelOut>
        rowKey="id"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data}
        empty={t("models.none")}
        columns={[
          {
            title: t("common.model"),
            minWidth: 200,
            render: (_, m) => <NameCell name={m.display_name} sub={m.name} mono tags={m.status !== "listed" && <Tag>{m.status_text}</Tag>} />,
          },
          { title: t("models.addedBy"), width: 180, render: (_, m) => <NameCell name={SOURCE[m.adoption!.source]} sub={dateTime(m.adoption!.created_at)} /> },
          {
            title: t("models.limits"),
            width: 220,
            render: (_, m) => (
              <span className="ops-tags">
                {limitText(m.adoption!.limit)}
                {m.adoption!.limit_overridden && <Tag color="processing">{t("common.custom")}</Tag>}
              </span>
            ),
          },
          { title: t("common.status"), width: 90, render: (_, m) => (m.adoption!.enabled ? <Tag color="success">{t("models.on")}</Tag> : <Tag>{t("models.off")}</Tag>) },
          {
            title: t("common.actions"),
            width: 130,
            render: (_, m) => (
              <RowActions
                items={[
                  { key: "limit", label: t("models.changeLimits"), primary: true, disabled: !admin, hint, onClick: () => setLimiting(m) },
                  { key: "remove", label: t("common.remove"), danger: true, disabled: !admin, hint, onClick: () => remove(m) },
                ]}
              />
            ),
          },
        ]}
      />
      {limiting && (
        <LimitModal
          model={limiting}
          onClose={() => setLimiting(null)}
          onSave={(v) => act(() => market.patch(`/market/tenants/${tenantId}/adoptions/${limiting.adoption!.id}`, v), t("common.saved"))}
        />
      )}
      {adding && (
        <AddModel
          taken={(q.data ?? []).map((m) => m.id)}
          onClose={() => setAdding(false)}
          onAdd={(id) => act(() => market.post(`/market/models/${id}/offer`, { tenants: [tenantId] }), t("models.added"))}
        />
      )}
    </>
  );
}

function LimitModal({ model: m, onSave, onClose }: { model: MarketModelOut; onSave: (v: LimitIO) => Promise<boolean>; onClose: () => void }) {
  const [form] = Form.useForm<LimitIO>();
  const [busy, setBusy] = useState(false);
  const own = m.adoption!.limit_overridden;
  async function save(v: LimitIO) {
    setBusy(true);
    if (await onSave({ rpm: v.rpm || null, concurrency: v.concurrency || null })) onClose();
    setBusy(false);
  }
  return (
    <Modal
      open
      title={t("models.limitsOf", { name: m.display_name })}
      okText={t("common.save")}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => form.submit()}
      footer={(origin) => (
        <>
          {own && (
            <Button disabled={busy} onClick={() => void save({ rpm: null, concurrency: null })}>
              {t("models.restore")}
            </Button>
          )}
          {origin}
        </>
      )}
    >
      <Form<LimitIO> form={form} layout="vertical" initialValues={own ? m.adoption!.limit : undefined} onFinish={(v) => void save(v)}>
        <Form.Item name="rpm" label={t("models.rpmLabel")}>
          <InputNumber min={1} style={{ width: "100%" }} placeholder={t("models.defaultRpm", { value: m.limit.rpm ?? t("common.unlimited") })} />
        </Form.Item>
        <Form.Item name="concurrency" label={t("models.concurrencyLabel")}>
          <InputNumber min={1} style={{ width: "100%" }} placeholder={t("models.defaultConcurrency", { value: m.limit.concurrency ?? t("common.unlimited") })} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

function AddModel({ taken, onAdd, onClose }: { taken: string[]; onAdd: (id: string) => Promise<boolean>; onClose: () => void }) {
  const q = useQuery({ queryKey: ["model-market"], queryFn: () => market.get("/market/models") });
  const [id, setId] = useState<string>();
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      title={t("models.add")}
      okText={t("common.add")}
      okButtonProps={{ disabled: !id }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={async () => {
        setBusy(true);
        if (await onAdd(id!)) onClose();
        setBusy(false);
      }}
    >
      <Form layout="vertical">
        <Form.Item label={t("common.model")} help={q.isLoadingError ? errorText(q.error) : undefined} validateStatus={q.isLoadingError ? "error" : undefined}>
          <Select
            showSearch
            optionFilterProp="label"
            placeholder={t("models.choose")}
            loading={q.isLoading}
            value={id}
            onChange={setId}
            options={(q.data ?? [])
              .filter((m) => m.status === "listed" && !taken.includes(m.id))
              .map((m) => ({ value: m.id, label: t("models.option", { displayName: m.display_name, name: m.name }) }))}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
