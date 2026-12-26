"use client";

import { NO_WRITE } from "@atlas/ops-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Form, Select } from "antd";
import { useState } from "react";

import { agent, KEY, SAVED, skill, useCan } from "./api";

export function SkillsDrawer({ current, onClose }: { current: string[]; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const can = useCan("atlas");
  const list = useQuery({ queryKey: ["market-skills"], queryFn: () => skill.get("/market/skills") });
  const [value, setValue] = useState(current);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const listed = (list.data ?? []).filter((m) => m.latest);
  const missing = list.data ? value.filter((v) => !listed.some((m) => m.slug === v.split("@")[0])) : [];

  async function save() {
    setBusy(true);
    try {
      qc.setQueryData(KEY.skills, await agent.put("/tenant-setup/skills", { skills: value }));
      message.success(SAVED);
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer title="默认技能" busy={busy} disabled={!can.write} hint={can.write ? undefined : NO_WRITE} onClose={onClose} onSubmit={() => void save()}>
      <ErrorBox error={error ?? list.error} />
      {missing.length > 0 && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={`${missing.join("、")} 不在技能市场或已下架，开通时将跳过`} />
      )}
      <Form layout="vertical">
        <Form.Item label="技能" tooltip="默认安装最新版本；输入「技能编码@版本号」可指定版本">
          <Select
            mode="tags"
            value={value}
            onChange={setValue}
            disabled={!can.write}
            loading={list.isLoading}
            placeholder="从技能市场选择"
            options={listed.map((m) => ({ value: m.slug, label: `${m.slug}（v${m.latest}）` }))}
            tokenSeparators={[",", " "]}
          />
        </Form.Item>
      </Form>
    </FormDrawer>
  );
}
