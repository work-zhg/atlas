"use client";

import { Icon } from "@atlas/ui";
import { Dropdown } from "antd";

import { t } from "../i18n";
import type { ApprovalMode } from "../lib/events";
import { APPROVAL_MODES, approvalMode } from "../lib/labels";
import styles from "./chat.module.css";

export function ModePicker({
  value,
  allowed,
  onChange,
  disabled = false,
}: {
  value: ApprovalMode;
  allowed: ApprovalMode[];
  onChange: (m: ApprovalMode) => void;
  disabled?: boolean;
}) {
  const options = APPROVAL_MODES.filter((m) => allowed.includes(m.value));
  if (options.length === 0) return null;
  const current = approvalMode(value);
  return (
    <Dropdown
      trigger={["click"]}
      disabled={disabled}
      menu={{
        selectable: true,
        selectedKeys: [value],
        onClick: ({ key }) => onChange(key as ApprovalMode),
        items: options.map((m) => ({
          key: m.value,
          label: (
            <div style={{ padding: "2px 0", maxWidth: 260 }}>
              <div style={{ fontWeight: 600 }}>{m.label}</div>
              <div style={{ fontSize: 12, color: "var(--fg-3)" }}>{m.hint}</div>
            </div>
          ),
        })),
      }}
    >
      <button type="button" className={styles.pill} disabled={disabled} title={current.hint} aria-label={t("mode.pickerLabel")}>
        <Icon name="shield" size={14} />
        {current.label}
        <Icon name="down" size={13} />
      </button>
    </Dropdown>
  );
}
