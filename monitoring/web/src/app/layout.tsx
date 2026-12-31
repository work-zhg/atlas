import type { Metadata } from "next";

import "@ant-design/v5-patch-for-react-19";
import { LanguageScript } from "@atlas/site";

import { Gate } from "@/components/Gate";
import { Providers } from "@/lib/providers";
import "@atlas/ui/src/theme/tokens.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "监控告警",
  description: "数据、服务超出预期时通知负责人",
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
