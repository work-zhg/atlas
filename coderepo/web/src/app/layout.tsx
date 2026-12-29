import type { Metadata } from "next";

import "@ant-design/v5-patch-for-react-19";
import { LanguageScript } from "@atlas/site";

import { Providers } from "@/lib/providers";
import "@atlas/ui/src/theme/tokens.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "代码仓库",
  description: "统一管代码托管实例上的账号、SSH 公钥和项目角色",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body>
        <LanguageScript />
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
