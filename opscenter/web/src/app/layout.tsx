import { OpsDocument } from "@atlas/ops-ui/src/document";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { Console } from "@/components/Console";

export const metadata: Metadata = { title: "运营中心", description: "管平台本身：租户、自助注册、接入的系统、运营审计" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <OpsDocument>
      <Console>{children}</Console>
    </OpsDocument>
  );
}
