import Script from "next/script";

import { start } from "./start";

const at = (path: string | undefined, otherwise: string) => (path ?? otherwise).replace(/\/+$/, "");

export function LanguageScript() {
  const words = `${at(process.env.NEXT_PUBLIC_BASE_PATH, "")}/locales/en-US.json`;
  const opened = `${at(process.env.NEXT_PUBLIC_UC_API_BASE, "/uc")}/api/v1/auth/locales`;
  return (
    <Script id="language" strategy="beforeInteractive">
      {`(${start.toString()})(${JSON.stringify(words)}, ${JSON.stringify(opened)})`}
    </Script>
  );
}
