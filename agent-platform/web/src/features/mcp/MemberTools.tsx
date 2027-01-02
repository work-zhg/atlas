"use client";

import { errorText } from "@atlas/ui";
import { EffectTag } from "@atlas/mcp-forms-ui";
import { App as AntdApp, Checkbox, Modal } from "antd";
import { useState } from "react";

import type { GwMember, GwTool } from "@/api/mcp-gateway";
import { Choices } from "@/components/flow/Flow";
import { t } from "@/i18n";
import styles from "./mcp.module.css";
import { aboutTool } from "./words";

const WHICH = [
  { value: "all" as const, title: t("scope.allTools"), hint: t("scope.allToolsHint") },
  { value: "some" as const, title: t("scope.someTools"), hint: t("scope.someToolsHint") },
];

interface MemberToolsProps {
  member: GwMember;
  tools: GwTool[];
  onSave: (tools: string[] | null) => Promise<unknown>;
  onClose: () => void;
}

export function MemberTools({ member, tools, onSave, onClose }: MemberToolsProps) {
  const { message } = AntdApp.useApp();
  const [picked, setPicked] = useState<string[] | null>(member.tools);
  const [saving, setSaving] = useState(false);
  const readOnly = tools.filter((one) => one.effect === "read").map((one) => one.name);
  const save = async () => {
    setSaving(true);
    try {
      await onSave(picked);
      onClose();
    } catch (e) {
      message.error(errorText(e as Error));
      setSaving(false);
    }
  };
  return (
    <Modal
      open
      width={640}
      title={t("scope.toolsOf", { name: member.name })}
      okButtonProps={{ disabled: picked?.length === 0, loading: saving }}
      onOk={() => void save()}
      onCancel={onClose}
    >
      <Choices
        label={t("studio.tools")}
        value={picked ? "some" : "all"}
        options={WHICH}
        onChange={(which) => setPicked(which === "all" ? null : (member.tools ?? readOnly))}
      />
      {picked && (
        <ul className={styles.picks}>
          {tools.map((one) => (
            <li key={one.name}>
              <Checkbox
                checked={picked.includes(one.name)}
                onChange={(e) => setPicked(e.target.checked ? [...picked, one.name] : picked.filter((x) => x !== one.name))}
              >
                <span className={styles.toolName}>{one.name}</span>
                <span className={styles.oneLine}>{aboutTool(one)}</span>
              </Checkbox>
              <EffectTag effect={one.effect} />
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}
