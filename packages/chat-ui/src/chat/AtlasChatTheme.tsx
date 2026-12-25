"use client";

import { ConfigProvider } from "antd";
import type { CSSProperties, ReactNode } from "react";

import { atlasTheme } from "@atlas/ui/src/theme/antd";

export function AtlasChatTheme({ children, style }: { children: ReactNode; style?: CSSProperties }) {
  return (
    <ConfigProvider theme={atlasTheme} button={{ autoInsertSpace: false }}>
      <div
        className="atlas-chat-root"
        style={{
          background: "var(--bg)",
          color: "var(--fg)",
          borderRadius: 12,
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
          ...style,
        }}
      >
        {children}
      </div>
    </ConfigProvider>
  );
}
