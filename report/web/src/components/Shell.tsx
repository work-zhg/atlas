"use client";

/**
 * report-ui 的骨架（原型 report.html）：顶栏「看板 / 数据集」两个一级菜单，下面是各自的左侧栏和内容。
 *
 *   看板     左侧：新建看板、搜索、收藏、按分组列（分组只是归类，不管权限）
 *   数据集   左侧：数据集、分析库（分析库只有报表管理员看得到）
 */
import { AppSwitcher, ucProfileUrl } from "@atlas/shell-ui";
import { Dropdown } from "antd";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { logout } from "@/lib/api";
import type { Me } from "@/lib/types";

import { Avatar } from "./common";
import { Icon } from "./Icon";

export function Shell({ me, children }: { me: Me; children: ReactNode }) {
  const pathname = usePathname();
  const inData = pathname.startsWith("/datasets") || pathname.startsWith("/connections");
  const menus = [
    { href: "/dashboards", label: "看板", icon: "board" as const, on: !inData },
    { href: "/datasets", label: "数据集", icon: "table" as const, on: inData },
  ];
  return (
    <div className="rp-app">
      <header className="rp-top">
        <Link href="/" className="rp-brand">
          <span className="rp-logo">
            <Icon name="chart" size={15} />
          </span>
          报表平台
        </Link>
        <nav className="rp-menus" aria-label="一级菜单">
          {menus.map((m) => (
            <Link key={m.href} href={m.href} className="rp-menu" aria-current={m.on ? "page" : undefined}>
              <Icon name={m.icon} />
              {m.label}
            </Link>
          ))}
        </nav>
        <div className="rp-top-right">
          <AppSwitcher current="report" />
          <Dropdown
            trigger={["click"]}
            placement="bottomRight"
            menu={{
              items: [
                {
                  key: "who",
                  disabled: true,
                  label: (
                    <div style={{ lineHeight: 1.4 }}>
                      <div style={{ color: "var(--fg)", fontWeight: 600 }}>{me.name}</div>
                      <div className="rp-xs rp-muted">{me.manager ? "报表管理员" : "成员"}</div>
                    </div>
                  ),
                },
                { type: "divider" },
                { key: "profile", icon: <Icon name="user" size={14} />, label: "个人中心" },
                { key: "logout", icon: <Icon name="logout" size={14} />, label: "退出登录" },
              ],
              onClick: ({ key }) => {
                if (key === "profile") window.location.assign(ucProfileUrl());
                if (key === "logout") void logout();
              },
            }}
          >
            <button type="button" className="rp-me" aria-label="我">
              <Avatar name={me.name} size={28} />
            </button>
          </Dropdown>
        </div>
      </header>
      <div className="rp-body">{children}</div>
    </div>
  );
}
