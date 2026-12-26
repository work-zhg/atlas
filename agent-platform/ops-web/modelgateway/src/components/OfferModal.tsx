"use client";

import { allActiveTenantIds, useTenants } from "@atlas/ops-ui";
import { errorText, useDebounced } from "@atlas/ui";
import { App, Form, Modal, Radio, Select } from "antd";
import { type ReactNode, useState } from "react";

import { gateway } from "@/lib/api";
import type { OpsMarketModel } from "@/lib/types";

export function OfferModal({ model: m, onClose }: { model: OpsMarketModel; onClose: () => void }) {
  const { message } = App.useApp();
  const [typed, setTyped] = useState("");
  const tenants = useTenants({ q: useDebounced(typed.trim(), 300), state: "active", limit: 50 });
  const [scope, setScope] = useState<"some" | "all">("some");
  const [picked, setPicked] = useState<{ value: string; label: ReactNode }[]>([]);
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    try {
      const chosen = scope === "all" ? await allActiveTenantIds() : picked.map((p) => p.value);
      const out = await gateway.post(`/market/models/${m.id}/offer`, { tenants: chosen });
      message.success(out.skipped ? `已添加到 ${out.added} 个企业，${out.skipped} 个企业已有该模型` : `已添加到 ${out.added} 个企业`);
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title={`将「${m.display_name}」添加到企业`}
      okText="添加"
      okButtonProps={{ disabled: scope === "some" && !picked.length }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => void submit()}
    >
      <Form layout="vertical">
        <Form.Item label="范围">
          <Radio.Group
            value={scope}
            onChange={(e) => setScope(e.target.value as "some" | "all")}
            options={[
              { value: "some", label: "指定企业" },
              { value: "all", label: "全部企业" },
            ]}
          />
        </Form.Item>
        {scope === "some" && (
          <Form.Item label="企业">
            <Select
              mode="multiple"
              labelInValue
              placeholder="搜索企业名称、企业代码"
              loading={tenants.isFetching}
              value={picked}
              onChange={setPicked}
              filterOption={false}
              onSearch={setTyped}
              options={(tenants.data?.data ?? []).map((t) => ({ value: t.id, label: `${t.name}（${t.code}）` }))}
            />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}
