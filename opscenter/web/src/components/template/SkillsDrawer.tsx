"use client";

import { NO_WRITE } from "@atlas/ops-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Form, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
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
    <FormDrawer title={t("template.skills")} busy={busy} disabled={!can.write} hint={can.write ? undefined : NO_WRITE} onClose={onClose} onSubmit={() => void save()}>
      <ErrorBox error={error ?? list.error} />
      {missing.length > 0 && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={t("skills.missing", { names: missing.join(t("common.listSeparator")) })} />
      )}
      <Form layout="vertical">
        <Form.Item label={t("common.skill")} tooltip={t("skills.versionNote")}>
          <Select
            mode="tags"
            value={value}
            onChange={setValue}
            disabled={!can.write}
            loading={list.isLoading}
            placeholder={t("skills.choose")}
            options={listed.map((m) => ({ value: m.slug, label: t("skills.option", { slug: m.slug, version: m.latest }) }))}
            tokenSeparators={[",", " "]}
          />
        </Form.Item>
      </Form>
    </FormDrawer>
  );
}
