"use client";

import { usePathParams } from "@atlas/site";
import { Icon } from "@atlas/ui";
import { Tooltip } from "antd";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { t } from "@/i18n";
import { DashboardSidebar } from "@/components/DashboardSidebar";

const KEY = "rp-sider-collapsed";

export default function DashboardsLayout({ children }: { children: ReactNode }) {
  const { id } = usePathParams("/dashboards/[id]");
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => setCollapsed(localStorage.getItem(KEY) === "1"), []);
  const toggle = (v: boolean) => {
    setCollapsed(v);
    localStorage.setItem(KEY, v ? "1" : "0");
  };
  const withSidebar = !!id && !pathname.endsWith("/edit");
  return (
    <>
      {withSidebar && !collapsed && <DashboardSidebar onCollapse={() => toggle(true)} />}
      {withSidebar && collapsed && (
        <aside className="rp-side-rail">
          <Tooltip title={t("sidebar.expandList")} placement="right">
            <button type="button" className="rp-icon-btn" onClick={() => toggle(false)} aria-label={t("sidebar.expand")}>
              <Icon name="panelLeft" size={16} />
            </button>
          </Tooltip>
        </aside>
      )}
      <main className="rp-main">{children}</main>
    </>
  );
}
