"use client";

import type { AdoptionSource, LimitIO, MarketModelOut, paths as ModelGateway } from "@atlas/api-types/modelgateway";
import { dateTime, NO_WRITE, opsOf, useAccess } from "@atlas/ops-ui";
import { DataTable, errorText, Icon, ListToolbar, NameCell, RowActions } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, InputNumber, Modal, Select, Tag } from "antd";
import { useState } from "react";

const market = opsOf<ModelGateway>("modelgateway");

const SOURCE: Record<AdoptionSource, string> = {
  OPEN_DEFAULT: "开通模板",
  TENANT: "企业添加",
  OPS_OFFER: "运营添加",
  MIGRATED: "历史迁移",
};

const limitText = (l: LimitIO) =>
  [l.rpm && `每分钟 ${l.rpm} 次`, l.concurrency && `并发 ${l.concurrency}`].filter(Boolean).join("，") || "不限";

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
      title: `移除「${m.display_name}」？`,
      content: "移除后，该企业不能再使用此模型，正在使用的智能体将调用失败。",
      okText: "移除",
      okButtonProps: { danger: true },
      onOk: () => act(() => market.del(`/market/tenants/${tenantId}/adoptions/${m.adoption!.id}`), "已移除"),
    });

  return (
    <>
      <ListToolbar
        extra={
          <Button icon={<Icon name="plus" size={14} />} disabled={!admin} title={hint} onClick={() => setAdding(true)}>
            添加模型
          </Button>
        }
      />
      <DataTable<MarketModelOut>
        rowKey="id"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data}
        empty="暂无模型"
        columns={[
          {
            title: "模型",
            minWidth: 200,
            render: (_, m) => <NameCell name={m.display_name} sub={m.name} mono tags={m.status !== "listed" && <Tag>{m.status_text}</Tag>} />,
          },
          { title: "添加方式", width: 180, render: (_, m) => <NameCell name={SOURCE[m.adoption!.source]} sub={dateTime(m.adoption!.created_at)} /> },
          {
            title: "调用限制",
            width: 220,
            render: (_, m) => (
              <span className="ops-tags">
                {limitText(m.adoption!.limit)}
                {m.adoption!.limit_overridden && <Tag color="processing">自定义</Tag>}
              </span>
            ),
          },
          { title: "状态", width: 90, render: (_, m) => (m.adoption!.enabled ? <Tag color="success">启用</Tag> : <Tag>停用</Tag>) },
          {
            title: "操作",
            width: 130,
            render: (_, m) => (
              <RowActions
                items={[
                  { key: "limit", label: "调整限制", primary: true, disabled: !admin, hint, onClick: () => setLimiting(m) },
                  { key: "remove", label: "移除", danger: true, disabled: !admin, hint, onClick: () => remove(m) },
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
          onSave={(v) => act(() => market.patch(`/market/tenants/${tenantId}/adoptions/${limiting.adoption!.id}`, v), "已保存")}
        />
      )}
      {adding && (
        <AddModel
          taken={(q.data ?? []).map((m) => m.id)}
          onClose={() => setAdding(false)}
          onAdd={(id) => act(() => market.post(`/market/models/${id}/offer`, { tenants: [tenantId] }), "已添加")}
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
      title={`调用限制：${m.display_name}`}
      okText="保存"
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => form.submit()}
      footer={(origin) => (
        <>
          {own && (
            <Button disabled={busy} onClick={() => void save({ rpm: null, concurrency: null })}>
              恢复默认
            </Button>
          )}
          {origin}
        </>
      )}
    >
      <Form<LimitIO> form={form} layout="vertical" initialValues={own ? m.adoption!.limit : undefined} onFinish={(v) => void save(v)}>
        <Form.Item name="rpm" label="每分钟调用次数">
          <InputNumber min={1} style={{ width: "100%" }} placeholder={`默认 ${m.limit.rpm ?? "不限"}`} />
        </Form.Item>
        <Form.Item name="concurrency" label="并发数">
          <InputNumber min={1} style={{ width: "100%" }} placeholder={`默认 ${m.limit.concurrency ?? "不限"}`} />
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
      title="添加模型"
      okText="添加"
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
        <Form.Item label="模型" help={q.isLoadingError ? errorText(q.error) : undefined} validateStatus={q.isLoadingError ? "error" : undefined}>
          <Select
            showSearch
            optionFilterProp="label"
            placeholder="选择已上架的模型"
            loading={q.isLoading}
            value={id}
            onChange={setId}
            options={(q.data ?? [])
              .filter((m) => m.status === "listed" && !taken.includes(m.id))
              .map((m) => ({ value: m.id, label: `${m.display_name}（${m.name}）` }))}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
