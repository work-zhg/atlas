import type { ReactNode } from "react";

/** 图表编辑器占满整个宽度（不带看板的左侧栏） */
export default function EditorLayout({ children }: { children: ReactNode }) {
  return <main className="rp-main" style={{ display: "flex", overflow: "hidden" }}>{children}</main>;
}
