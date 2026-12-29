import type { Metadata } from "next";

import "@ant-design/v5-patch-for-react-19";
import { LanguageScript } from "@atlas/site";

import { Gate } from "@/components/Gate";
import { Providers } from "@/lib/providers";
import "@atlas/ui/src/theme/tokens.css";
import "katex/dist/katex.min.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "Wiki",
  description: "企业的文件库",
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
