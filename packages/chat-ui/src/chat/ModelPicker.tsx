"use client";

import { Icon } from "@atlas/ui";
import { Dropdown } from "antd";

import { t } from "../i18n";
import type { ModelInfo } from "../api/types";
import styles from "./chat.module.css";

export function ModelPicker({
  value,
  defaultModel,
  models,
  onChange,
  disabled = false,
  locked,
  replaced,
  loading = false,
}: {
  value: string;
  defaultModel: string;
  models: ModelInfo[];
  onChange: (model: string) => void;
  disabled?: boolean;
  locked?: string;
  replaced?: ModelInfo;
  loading?: boolean;
}) {
  const label = models.find((m) => m.model === value)?.display_name || (loading ? t("common.model") : value);
  const notice = replaced
    ? t("model.replaced", { which: replaced.model === defaultModel ? t("model.defaultModel") : t("model.lastUsed"), old: replaced.display_name || replaced.model, label })
    : undefined;
  if (locked || models.length === 0) {
    return (
      <span className={styles.pill} style={{ cursor: "default" }} title={locked ?? t("common.model")}>
        <Icon name="brain" size={14} />
        {label}
      </span>
    );
  }
  return (
    <Dropdown
      trigger={["click"]}
      disabled={disabled}
      menu={{
        selectable: true,
        selectedKeys: [value],
        onClick: ({ key }) => onChange(key),
        items: models.map((m) => {
          const notes = [m.model === defaultModel && t("model.agentDefault"), !m.is_available && t("model.unavailable")].filter(Boolean);
          return {
            key: m.model,
            disabled: !m.is_available,
            label: (
              <div style={{ padding: "2px 0", maxWidth: 280 }}>
                <div style={{ fontWeight: 600 }}>{m.display_name || m.model}</div>
                {notes.length > 0 && <div style={{ fontSize: 12, color: "var(--fg-3)" }}>{notes.join(" · ")}</div>}
              </div>
            ),
          };
        }),
      }}
    >
      <button type="button" className={styles.pill} disabled={disabled} title={notice ?? t("model.choose")} aria-label={t("common.model")}>
        <Icon name={notice ? "alert" : "brain"} size={14} style={notice ? { color: "var(--warning)" } : undefined} />
        {label}
        <Icon name="down" size={13} />
      </button>
    </Dropdown>
  );
}
