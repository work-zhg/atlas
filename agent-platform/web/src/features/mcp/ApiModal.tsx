"use client";

import { errorText, FormDrawer } from "@atlas/ui";
import { GW_EFFECT, type GwEffect, type GwRestMapping, RestMappingFields, restMappingOf } from "@atlas/mcp-forms-ui";
import { App as AntdApp, Button, Input, Select } from "antd";
import { useState } from "react";

import { type GwServiceDetail, type GwTool, useToolActions } from "@/api/mcp-gateway";
import { t } from "@/i18n";
import { Field } from "./AddressFields";
import styles from "./mcp.module.css";
import { baseUrlOf } from "./words";

const EFFECTS = Object.entries(GW_EFFECT).map(([value, { label }]) => ({ value: value as GwEffect, label }));

interface ApiModalProps {
  service: GwServiceDetail;
  tool?: GwTool;
  onClose: () => void;
}

export function ApiModal({ service, tool, onClose }: ApiModalProps) {
  const { modal, message } = AntdApp.useApp();
  const { add, update, remove } = useToolActions(service.name);
  const [name, setName] = useState(tool?.name ?? "");
  const [description, setDescription] = useState(tool?.description ?? "");
  const [effect, setEffect] = useState<GwEffect>(tool?.effect ?? "read");
  const [mapping, setMapping] = useState<GwRestMapping>(restMappingOf(tool?.mapping));
  const rest = service.kind === "rest";

  const save = async () => {
    const said = { description: description.trim(), effect, ...(rest && { mapping: { ...mapping } }) };
    try {
      if (tool) await update.mutateAsync({ tool: tool.name, ...said });
      else await add.mutateAsync({ name, mapping: {}, ...said });
      message.success(t("common.saved"));
      onClose();
    } catch (e) {
      message.error(errorText(e as Error));
    }
  };
  const askRemove = (one: GwTool) =>
    modal.confirm({
      title: t("service.deleteToolNamed", { name: one.name }),
      content: t("mcp.deleteToolWarning"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () => remove.mutateAsync(one.name).then(onClose, (e: Error) => void message.error(errorText(e))),
    });

  return (
    <FormDrawer
      width={900}
      title={tool ? t("service.editTool", { name: tool.name }) : t("service.addApi")}
      busy={add.isPending || update.isPending}
      disabled={!name.trim() || !description.trim()}
      onClose={onClose}
      onSubmit={() => void save()}
      extra={
        tool && (
          <Button danger onClick={() => askRemove(tool)}>
            {t("service.deleteTool")}
          </Button>
        )
      }
    >
      <div className={styles.pairFields}>
        <Field label={t("gateway.toolName")}>
          <Input
            className={styles.mono}
            value={name}
            disabled={!!tool}
            aria-label={t("gateway.toolName")}
            placeholder={t("service.toolNameHint")}
            onChange={(e) => setName(e.target.value.trim())}
          />
        </Field>
        <Field label={t("mcp.impact")}>
          <Select className={styles.wide} aria-label={t("mcp.impact")} value={effect} onChange={setEffect} options={EFFECTS} />
        </Field>
      </div>
      <Field label={t("common.description")}>
        <Input.TextArea
          rows={2}
          value={description}
          aria-label={t("common.description")}
          placeholder={t("service.descriptionHint")}
          onChange={(e) => setDescription(e.target.value)}
        />
      </Field>
      {rest && <RestMappingFields value={mapping} onChange={setMapping} baseUrl={baseUrlOf(service)} />}
    </FormDrawer>
  );
}
