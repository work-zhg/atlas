"use client";

import { Icon } from "@atlas/ui";
import { App as AntdApp, Button, Input, Upload } from "antd";
import type { ReactNode } from "react";

import type { GwConnectProblem, GwKind } from "@/api/mcp-gateway";
import { t } from "@/i18n";
import { ABOUT_DESCRIPTOR, type Address, type From, readFile } from "./address";
import styles from "./mcp.module.css";
import { KINDS } from "./words";

interface AddressFieldsProps {
  kind: GwKind;
  value: Address;
  problem?: GwConnectProblem;
  disabled?: boolean;
  onChange: (next: Address) => void;
  onEnter: () => void;
}

const ACCEPT: Record<GwKind, string> = { mcp: "", rest: ".json,.yaml,.yml", grpc: ".pb,.desc,.protoset,.bin" };

export function AddressFields({ kind, value, problem, disabled, onChange, onEnter }: AddressFieldsProps) {
  const words = KINDS[kind];
  const set = (patch: Partial<Address>) => onChange({ ...value, ...patch });
  const { from } = value;
  const input = (of: "url" | "baseUrl", label: string, placeholder: string) => (
    <Field label={label}>
      <Input
        value={value[of]}
        aria-label={label}
        placeholder={placeholder}
        disabled={disabled}
        onChange={(e) => set({ [of]: e.target.value })}
        onPressEnter={onEnter}
      />
    </Field>
  );
  const turnTo = (to: From, label: string) => <a onClick={() => set({ from: to })}>{label}</a>;
  const byFile = from === "file";
  const wantsFile = byFile || (kind === "grpc" && !!problem && ABOUT_DESCRIPTOR.includes(problem));
  const upload = (
    <Field label={kind === "grpc" ? t("connect.descriptor") : words.address}>
      <FilePicker accept={ACCEPT[kind]} file={value.file} disabled={disabled} onPick={(file) => set({ file, from: "file" })} />
    </Field>
  );

  if (kind !== "rest")
    return (
      <>
        {input("url", words.address, words.example)}
        <div className={styles.hint}>{words.addressHint}</div>
        {wantsFile && upload}
      </>
    );
  return (
    <>
      {from === "url" && input("url", words.address, words.example)}
      {byFile && upload}
      {from !== "manual" && <div className={styles.hint}>{words.addressHint}</div>}
      {(from === "manual" || problem === "base_url_missing" || value.baseUrl) &&
        input("baseUrl", t("connect.baseUrl"), "https://example.com/api")}
      <div className={styles.links}>
        {from !== "url" && turnTo("url", t("connect.byUrl"))}
        {from !== "file" && turnTo("file", t("connect.byFile"))}
        {from !== "manual" && turnTo("manual", t("connect.byHand"))}
      </div>
    </>
  );
}

export function Field({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className={styles.field}>
      <div className={styles.fieldLabel}>{label}</div>
      {children}
    </div>
  );
}

interface FilePickerProps {
  accept: string;
  file: Address["file"];
  disabled?: boolean;
  onPick: (file: Address["file"]) => void;
}

export function FilePicker({ accept, file, disabled, onPick }: FilePickerProps) {
  const { message } = AntdApp.useApp();
  return (
    <Upload
      accept={accept}
      showUploadList={false}
      disabled={disabled}
      beforeUpload={(picked) => {
        readFile(picked).then(onPick, () => message.error(t("connect.fileUnreadable")));
        return false;
      }}
    >
      <Button icon={<Icon name="upload" size={14} />}>{file?.name ?? t("draft.chooseFile")}</Button>
    </Upload>
  );
}
