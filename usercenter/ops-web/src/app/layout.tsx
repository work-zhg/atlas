import { ServiceConsole } from "@atlas/ops-ui";
import { OpsDocument } from "@atlas/ops-ui/src/document";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AppList } from "@/components/AppList";
import { app } from "@/ops";

export const metadata: Metadata = { title: app.title };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <OpsDocument>
      <ServiceConsole app={app} side={<AppList />}>{children}</ServiceConsole>
    </OpsDocument>
  );
}
