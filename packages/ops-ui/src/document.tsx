/** 运营应用的根布局（服务端组件）：各应用的 app/layout.tsx 用它，从 "@atlas/ops-ui/src/document" 引入。 */
import "@ant-design/v5-patch-for-react-19";
import type { ReactNode } from "react";

import "@atlas/ui/src/theme/tokens.css";

import "./ops.css";
import { Providers } from "./providers";

export function OpsDocument({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
