import { OpsShell } from "@atlas/ops-ui";
import { OpsDocument } from "@atlas/ops-ui/src/document";
import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "运营中心" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <OpsDocument>
      <OpsShell site="modelgateway">{children}</OpsShell>
    </OpsDocument>
  );
}
