"use client";

import { errorText } from "@atlas/ui";
import { App as AntdApp, Input } from "antd";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import styles from "./skills.module.css";

interface Asking {
  title: string;
  label: string;
  placeholder?: string;
  required?: boolean;
  okText?: string;
  about?: ReactNode;
  onSubmit: (said: string) => Promise<unknown>;
}

export function useAskReason() {
  const { modal, message } = AntdApp.useApp();
  return ({ title, label, placeholder, required, okText, about, onSubmit }: Asking) => {
    let said = "";
    const dialog = modal.confirm({
      title,
      icon: null,
      width: 520,
      okText: okText ?? t("common.ok"),
      okButtonProps: { disabled: required },
      cancelText: t("common.cancel"),
      content: (
        <>
          {about}
          <div className={styles.fieldLabel}>{label}</div>
          <Input.TextArea
            autoFocus
            rows={3}
            maxLength={500}
            aria-label={label}
            placeholder={placeholder ?? (required ? t("common.required") : t("common.optional"))}
            onChange={(e) => {
              said = e.target.value.trim();
              if (required) dialog.update({ okButtonProps: { disabled: !said } });
            }}
          />
        </>
      ),
      onOk: () =>
        onSubmit(said).catch((e: Error) => {
          message.error(errorText(e));
          throw e;
        }),
    });
  };
}
