import type { ReactNode } from "react";

export default function EditorLayout({ children }: { children: ReactNode }) {
  return <main className="rp-main" style={{ display: "flex", overflow: "hidden" }}>{children}</main>;
}
