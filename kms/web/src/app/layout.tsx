import type { Metadata } from "next";

import "@ant-design/v5-patch-for-react-19";

import { Providers } from "@/lib/providers";
import "@atlas/ui/src/theme/tokens.css";
import "./globals.css";

export const metadata: Metadata = { title: "密钥管理", description: "密钥的创建、授权、轮换和审计" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
