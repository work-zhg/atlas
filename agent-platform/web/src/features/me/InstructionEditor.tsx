"use client";

import { errorText, useLeaveGuard } from "@atlas/ui";
import { Alert, App, Button, Input } from "antd";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { useInstruction, useSaveInstruction } from "@/api/context";

export function InstructionEditor({
  scope,
  placeholder,
  hint,
}: {
  scope: "me" | "tenant";
  placeholder: string;
  hint: string;
}) {
  const { message } = App.useApp();
  const q = useInstruction(scope);
  const save = useSaveInstruction(scope);
  const [text, setText] = useState("");
  useEffect(() => {
    if (q.data) setText(q.data.content);
  }, [q.data]);

  const dirty = !!q.data && text !== q.data.content;
  useLeaveGuard(dirty);

  if (q.error) return <Alert type="error" showIcon message={errorText(q.error, t("capacity.loadFailed"))} />;
  return (
    <>
      <Input.TextArea
        rows={8}
        value={text}
        placeholder={placeholder}
        onChange={(e) => setText(e.target.value)}
        maxLength={q.data?.max_chars ?? 10000}
        showCount
      />
      <div style={{ display: "flex", alignItems: "center", gap: 12, marginTop: 14 }}>
        <span style={{ fontSize: 12.5, color: "var(--fg-3)" }}>{hint}</span>
        <Button
          type="primary"
          style={{ marginLeft: "auto" }}
          loading={save.isPending}
          disabled={!dirty}
          onClick={() =>
            save
              .mutateAsync(text)
              .then(() => message.success(t("memory.savedNextTurn")))
              .catch((e: Error) => message.error(errorText(e)))
          }
        >
          {t("common.save")}
        </Button>
      </div>
    </>
  );
}
