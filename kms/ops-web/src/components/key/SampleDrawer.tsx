"use client";

import { copyText } from "@atlas/ui";
import { App, Button, Drawer } from "antd";

import { t } from "@/i18n";
import type { KeyDetail } from "@/lib/types";

const sample = (caller: string, key: string) => t("sample.code", { caller, key });

export function SampleDrawer({ k, onClose }: { k: KeyDetail; onClose: () => void }) {
  const { message } = App.useApp();
  const code = sample(Object.keys(k.callers)[0] ?? "your-app", k.code);
  const copy = async () => {
    if (await copyText(code)) message.success(t("common.copied"));
  };
  return (
    <Drawer open width={680} title={t("key.sample")} onClose={onClose} extra={<Button onClick={() => void copy()}>{t("common.copy")}</Button>}>
      <pre className="ops-code">{code}</pre>
    </Drawer>
  );
}
