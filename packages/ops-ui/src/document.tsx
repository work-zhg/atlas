import "@ant-design/v5-patch-for-react-19";
import { LanguageScript } from "@atlas/site";
import type { ReactNode } from "react";

import "@atlas/ui/src/theme/tokens.css";

import "./ops.css";
import { Providers } from "./providers";

export function OpsDocument({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body>
        <LanguageScript />
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
