import type { Metadata } from "next";

import "@ant-design/v5-patch-for-react-19";
import { LanguageScript } from "@atlas/site";

import { Gate } from "@/components/Gate";
import { Providers } from "@/lib/providers";
import "@atlas/ui/src/theme/tokens.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "消息服务",
  description: "验证渠道账号，管理机器人",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body>
        <LanguageScript />
        <Providers>
          <Gate>{children}</Gate>
        </Providers>
      </body>
    </html>
  );
}
