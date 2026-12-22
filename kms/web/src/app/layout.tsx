import type { Metadata } from "next";

import "@ant-design/v5-patch-for-react-19";

import { Providers } from "@/lib/providers";
import "@atlas/ui/src/theme/tokens.css";
import "./globals.css";

export const metadata: Metadata = { title: "密钥管理", description: "平台统一的钥匙柜：密钥、调用方、审计、根密钥" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
