"use client";

import type { MeOut } from "@atlas/api-types/message";
import { AppSwitcher, UserAvatar, ucProfileUrl } from "@atlas/shell-ui";
import { Icon } from "@atlas/ui";
import { logout } from "@atlas/web-core";
import { Dropdown } from "antd";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

export function Shell({ me, children }: { me: MeOut; children: ReactNode }) {
  const inBots = usePathname().startsWith("/bots");
  return (
    <div className="ms-app">
      <header className="ms-top">
        <Link href="/" className="ms-brand">
          <span className="ms-logo">
            <Icon name="chat" size={15} />
          </span>
          消息服务
        </Link>
        <nav className="ms-menus" aria-label="一级菜单">
          <Link href="/" className="ms-menu" aria-current={inBots ? undefined : "page"}>
            <Icon name="user" />
            我的渠道账号
          </Link>
          {me.manager && (
            <Link href="/bots" className="ms-menu" aria-current={inBots ? "page" : undefined}>
              <Icon name="bot" />
              机器人
            </Link>
          )}
        </nav>
        <div className="ms-top-right">
          <AppSwitcher current="message" />
          <Dropdown
            trigger={["click"]}
            placement="bottomRight"
            menu={{
              items: [
                { key: "who", disabled: true, label: me.name },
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
            <button type="button" className="ms-me" aria-label="我">
              <UserAvatar name={me.name} />
            </button>
          </Dropdown>
        </div>
      </header>
      <main className="ms-main">{children}</main>
    </div>
  );
}
