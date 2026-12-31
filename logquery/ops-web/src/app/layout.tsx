import { OpsShell } from "@atlas/ops-ui";
import { OpsDocument } from "@atlas/ops-ui/src/document";
import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "日志查询" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <OpsDocument>
      <OpsShell site="logquery">{children}</OpsShell>
    </OpsDocument>
  );
}
