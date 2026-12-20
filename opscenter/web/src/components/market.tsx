"use client";

/**
 * 模型市场（agent-platform/doc/design/model-market-design.html）在运营中心：「系统 › 模型市场」页和
 * 租户详情的「模型市场」页签共用的部分。
 *
 * ★ 企业添加的是「使用权」（引用），上游和密钥留在平台；运营中心只看到企业从市场添加了哪些、
 *   在不在用、上限，看不到企业自己登记的模型，也不放调用统计。
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, InputNumber, Modal, Space, Table, Tag, Tooltip } from "antd";
import { useState } from "react";

import { INTERFACE_LABEL } from "@atlas/model-params-ui";

import { ErrorBox, OBSERVER_TIP, errorText } from "@/components/common";
import { sys } from "@/lib/api";
import { dateTime } from "@/lib/format";
import type { MarketCaps, MarketLimit, MarketModel, MarketStatus } from "@/lib/types";

export const ADOPTION_SOURCE: Record<string, string> = {
  OPEN_DEFAULT: "开通时自动添加",
  TENANT: "企业自己添加",
  OPS_OFFER: "运营提供",
  MIGRATED: "由企业自己登记的转来",
};

/** 模型支持的接口（中文） */
export function interfacesText(caps: Pick<MarketCaps, "interfaces">): string {
  return caps.interfaces.map((i) => INTERFACE_LABEL[i] ?? i).join("、");
}

export function limitText(l: MarketLimit): string {
  const parts = [l.rpm ? `每分钟 ${l.rpm} 次` : "", l.concurrency ? `同时 ${l.concurrency} 个` : ""].filter(Boolean);
  return parts.length ? parts.join("、") : "不限";
}

export function MarketStatusTag({ status, text }: { status: MarketStatus; text?: string }) {
  const color = { listed: "success", delisted: "default", disabled: "error" }[status];
  return <Tag color={color}>{text ?? { listed: "上架中", delisted: "已下架", disabled: "已停用" }[status]}</Tag>;
}

/** 每分钟几次、同时几个。留空的含义看调用方（模型上的默认值：不限；单个企业：用默认值） */
export function LimitModal({
  title,
  value,
  hint,
  onSave,
  onReset,
  onClose,
}: {
  title: string;
  value: MarketLimit;
  hint: string;
  onSave: (v: MarketLimit) => Promise<boolean>;
  onReset?: () => Promise<boolean>;
  onClose: () => void;
}) {
  const [rpm, setRpm] = useState<number | null>(value.rpm);
  const [conc, setConc] = useState<number | null>(value.concurrency);
  const [busy, setBusy] = useState(false);
  const done = async (fn: () => Promise<boolean>) => {
    setBusy(true);
    if (await fn()) onClose();
    setBusy(false);
  };
  return (
    <Modal
      open
      title={title}
      onCancel={onClose}
      footer={
        <Space>
          {onReset && (
            <Button disabled={busy} onClick={() => void done(onReset)}>
              恢复默认
            </Button>
          )}
          <Button onClick={onClose}>取消</Button>
          <Button type="primary" loading={busy} onClick={() => void done(() => onSave({ rpm: rpm || null, concurrency: conc || null }))}>
            保存
          </Button>
        </Space>
      }
    >
      <div className="ops-cols-2">
        <div>
          <div className="ops-sub" style={{ marginBottom: 6 }}>
            每分钟最多
          </div>
          <InputNumber min={1} style={{ width: "100%" }} placeholder="不限" value={rpm} onChange={(v) => setRpm(v)} addonAfter="次" />
        </div>
        <div>
          <div className="ops-sub" style={{ marginBottom: 6 }}>
            同时最多
          </div>
          <InputNumber min={1} style={{ width: "100%" }} placeholder="不限" value={conc} onChange={(v) => setConc(v)} addonAfter="个请求" />
        </div>
      </div>
      <div className="ops-sub" style={{ marginTop: 10 }}>
        {hint}
      </div>
    </Modal>
  );
}

/** 租户详情 › 模型市场：这个企业从市场添加了哪些；调上限、撤回 */
export function TenantMarket({ system, tenantId, admin }: { system: string; tenantId: string; admin: boolean }) {
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const key = ["tenant-market", system, tenantId];
  const q = useQuery({ queryKey: key, queryFn: () => sys(system).get<MarketModel[]>(`/market/tenants/${tenantId}/adoptions`) });
  const [limiting, setLimiting] = useState<MarketModel | null>(null);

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

  const revoke = (m: MarketModel) =>
    modal.confirm({
      title: `从这个企业撤回 ${m.display_name}`,
      okText: "撤回",
      okButtonProps: { danger: true },
      content: "这个企业的模型列表里不再有它，分配了它的 Key 里它不再生效（智能体会调用失败）。用于企业滥用、或协商后收回；会记运营审计。",
      onOk: () => act(() => sys(system).del(`/market/tenants/${tenantId}/adoptions/${m.adoption!.id}`), "已撤回"),
    });

  return (
    <>
      <ErrorBox error={q.error} />
      <Alert type="info" showIcon style={{ marginBottom: 12 }} message="这个企业从模型市场添加的模型。企业自己登记的模型在企业里管，运营中心看不到" />
      <Table<MarketModel>
        rowKey="id"
        pagination={false}
        loading={q.isLoading}
        dataSource={q.data ?? []}
        locale={{ emptyText: "还没有从模型市场添加模型" }}
        columns={[
          {
            title: "模型",
            render: (_, m) => (
              <div>
                <b>{m.display_name}</b> {m.status !== "listed" && <MarketStatusTag status={m.status} text={`市场${m.status_text}`} />}
                <div className="ops-sub ops-mono">{m.name}</div>
              </div>
            ),
          },
          {
            title: "怎么添加的",
            render: (_, m) => (
              <div>
                {ADOPTION_SOURCE[m.adoption!.source] ?? m.adoption!.source}
                <div className="ops-sub">{dateTime(m.adoption!.created_at)}</div>
              </div>
            ),
          },
          {
            title: "在本企业",
            render: (_, m) => (
              <Space size={4}>
                {m.adoption!.enabled ? <Tag color="success">在用</Tag> : <Tag>企业自己停用的</Tag>}
                <Tag>{m.adoption!.visibility === "public" ? "全员可选" : "授权后可选"}</Tag>
              </Space>
            ),
          },
          {
            title: "上限",
            render: (_, m) =>
              m.adoption!.limit_overridden ? (
                <div>
                  {limitText(m.adoption!.limit)}
                  <div className="ops-sub">单独调过（默认 {limitText(m.limit)}）</div>
                </div>
              ) : (
                <span className="ops-muted">默认 · {limitText(m.limit)}</span>
              ),
          },
          {
            title: "",
            align: "right",
            render: (_, m) => (
              <Tooltip title={admin ? undefined : OBSERVER_TIP}>
                <Space size={0}>
                  <Button size="small" type="link" disabled={!admin} onClick={() => setLimiting(m)}>
                    调上限
                  </Button>
                  <Button size="small" type="link" danger disabled={!admin} onClick={() => revoke(m)}>
                    撤回
                  </Button>
                </Space>
              </Tooltip>
            ),
          },
        ]}
      />
      {limiting && (
        <LimitModal
          title={`这个企业用 ${limiting.display_name} 的上限`}
          value={limiting.adoption!.limit}
          hint={`默认是 ${limitText(limiting.limit)}。给付费客户、内部团队调高；用得太凶的调低。留空的一项用默认值`}
          onSave={(v) => act(() => sys(system).patch(`/market/tenants/${tenantId}/adoptions/${limiting.adoption!.id}`, v), "上限已保存")}
          onReset={() =>
            act(() => sys(system).patch(`/market/tenants/${tenantId}/adoptions/${limiting.adoption!.id}`, { rpm: null, concurrency: null }), "已恢复默认上限")
          }
          onClose={() => setLimiting(null)}
        />
      )}
    </>
  );
}
