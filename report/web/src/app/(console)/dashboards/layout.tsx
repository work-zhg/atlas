"use client";

import type { ReactNode } from "react";

import { DashboardSidebar } from "@/components/DashboardSidebar";

export default function DashboardsLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <DashboardSidebar />
      <main className="rp-main">{children}</main>
    </>
  );
}
