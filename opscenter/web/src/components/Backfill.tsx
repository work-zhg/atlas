"use client";

import { api, useSystems, withCapability } from "@atlas/ops-ui";
import { errorText } from "@atlas/ui";
import { App, Form, Modal, Select } from "antd";
import { useState } from "react";

export function Backfill({ onClose }: { onClose: () => void }) {
  const { message } = App.useApp();
  const { data } = useSystems();
  const [system, setSystem] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function start() {
    setBusy(true);
    try {
      const out = await api.post(`/systems/${system}/backfill`);
      message.success(
        `已开始为 ${out.started} 个企业补建` + (out.skipped.length ? `，${out.skipped.join("、")} 有进行中的操作，已跳过` : ""),
      );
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
      title="补建系统数据"
      okText="开始补建"
      okButtonProps={{ disabled: !system }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => void start()}
    >
      <p>为全部现有企业创建所选系统的数据，已创建的不受影响。</p>
      <Form layout="vertical">
        <Form.Item label="系统">
          <Select
            showSearch
            optionFilterProp="label"
            placeholder="选择系统"
            value={system}
            onChange={setSystem}
            options={withCapability(data, "lifecycle").map((s) => ({
              value: s.code,
              label: s.key_configured ? s.name : `${s.name}（未配置密钥）`,
              disabled: !s.key_configured,
            }))}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
