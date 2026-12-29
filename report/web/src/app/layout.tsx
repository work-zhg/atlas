import type { Metadata } from "next";

import "@ant-design/v5-patch-for-react-19";
import { LanguageScript } from "@atlas/site";

import { Providers } from "@/lib/providers";
import "@atlas/ui/src/theme/tokens.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "报表平台",
  description: "数据集与看板",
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
