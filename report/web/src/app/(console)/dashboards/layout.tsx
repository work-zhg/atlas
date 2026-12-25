"use client";

/** 看板区：列表页占满整宽；打开一个看板时左边是可收起的看板切换栏；编辑看板时不显示。 */
import { usePathParams } from "@atlas/site";
import { Icon } from "@atlas/ui";
import { Tooltip } from "antd";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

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
          <Tooltip title="展开看板列表" placement="right">
            <button type="button" className="rp-icon-btn" onClick={() => toggle(false)} aria-label="展开侧栏">
              <Icon name="panelLeft" size={16} />
            </button>
          </Tooltip>
        </aside>
      )}
      <main className="rp-main">{children}</main>
    </>
  );
}
