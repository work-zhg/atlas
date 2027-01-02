"use client";

import { errorText } from "@atlas/ui";
import { App as AntdApp, Button, Input, Modal } from "antd";
import { useState } from "react";

import { useDescriptionActions } from "@/api/descriptions";
import { type GwServiceDetail, useServiceActions } from "@/api/mcp-gateway";
import { Spinner } from "@/components/flow/Flow";
import { Wording } from "@/features/descriptions/DescriptionBox";
import { t } from "@/i18n";
import { Field } from "./AddressFields";
import { useTested } from "./descriptions";
import styles from "./mcp.module.css";

const ABOUT_MAX = 2000;

export function EditServiceModal({ service, onClose }: { service: GwServiceDetail; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const { patch } = useServiceActions(service.name);
  const [title, setTitle] = useState(service.display_name);
  const [about, setAbout] = useState(service.description);
  const save = () =>
    patch.mutate(
      { display_name: title.trim(), description: about.trim() },
      {
        onSuccess: () => {
          message.success(t("common.saved"));
          onClose();
        },
        onError: (e) => void message.error(errorText(e)),
      },
    );
  return (
    <Modal
      open
      width={620}
      title={t("mcp.editService")}
      okText={t("common.save")}
      okButtonProps={{ disabled: !title.trim(), loading: patch.isPending }}
      onOk={save}
      onCancel={onClose}
    >
      <Field label={t("mcp.serviceName")}>
        <Input value={title} maxLength={100} aria-label={t("mcp.serviceName")} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <Field label={t("mcp.serviceAbout")}>
        <Input.TextArea
          rows={4}
          value={about}
          maxLength={ABOUT_MAX}
          aria-label={t("mcp.serviceAbout")}
          onChange={(e) => setAbout(e.target.value)}
        />
      </Field>
      <AboutSuggestion service={service} onUse={setAbout} />
    </Modal>
  );
}

function AboutSuggestion({ service, onUse }: { service: GwServiceDetail; onUse: (text: string) => void }) {
  const { message } = AntdApp.useApp();
  const tested = useTested(service).service;
  const { suggest } = useDescriptionActions(tested?.id ?? "");
  if (!tested?.id || !tested.score) return null;
  if (suggest.isPending || tested.progress)
    return (
      <div className={styles.suggesting}>
        <Spinner />
        {t("description.writing")}
      </div>
    );
  const { suggestion } = tested;
  if (suggestion)
    return (
      <>
        <div className={styles.fieldLabel}>{t("description.suggestion")}</div>
        <Wording text={suggestion.text} limit={tested.limit} />
        <div className={styles.actions}>
          <Button type="primary" ghost onClick={() => onUse(suggestion.text)}>
            {t("description.adopt")}
          </Button>
        </div>
      </>
    );
  return (
    <div className={styles.actions}>
      {tested.suggestion_state === "no_better" && <span className={styles.faint}>{t("description.noBetter")}</span>}
      <Button onClick={() => suggest.mutate(undefined, { onError: (e) => void message.error(errorText(e)) })}>
        {t("description.suggest")}
      </Button>
    </div>
  );
}
