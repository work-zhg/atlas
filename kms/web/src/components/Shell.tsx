"use client";

/**
 * kms-ui 的骨架：顶部一级菜单（密钥、审计、根密钥、系统参数）+ 内容区。页面少，不要左侧二级菜单（原型 kms.html）。
 *
 * ★ 品牌旁的「平台」标签 + 环境名：管的是整个平台的密钥（所有租户、所有系统），提醒一下。
 * ★ 管理员是用户中心系统租户里的人（统一登录）：右上角账号菜单写清楚级别和有没有 kms:audit，
 *   要权限请到用户中心。
 */
import { useQueryClient } from "@tanstack/react-query";
import { Dropdown, Tag } from "antd";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { logout as ucLogout } from "@/lib/api";
import { LEVEL_TEXT } from "@/lib/session";
import type { Me } from "@/lib/types";

import { Avatar } from "./common";
import { Icon, type IconName } from "./Icon";
import styles from "./shell.module.css";

const MENUS: { href: string; label: string; icon: IconName }[] = [
  { href: "/keys", label: "密钥", icon: "key" },
  { href: "/audit", label: "审计", icon: "scroll" },
  { href: "/root", label: "根密钥", icon: "shield" },
  { href: "/settings", label: "系统参数", icon: "server" },
];

export function Shell({ me, children }: { me: Me; children: ReactNode }) {
  const pathname = usePathname();
  const qc = useQueryClient();
  const [host, setHost] = useState("");
  useEffect(() => setHost(window.location.host), []);
  const perKey = Object.keys(me.key_levels).length;

  return (
    <div className={styles.app}>
      <header className={styles.top}>
        <Link href="/keys" className={styles.brand}>
          <span className={styles.logo}>
            <Icon name="key" size={15} />
          </span>
          密钥管理
          <span className={styles.brandTag} title="管的是整个平台的密钥：所有租户、所有系统">
            平台
          </span>
        </Link>
        <nav className={styles.menus} aria-label="一级菜单">
          {MENUS.map((m) => (
            <Link
              key={m.href}
              href={m.href}
              className={styles.menu}
              aria-current={pathname === m.href || pathname.startsWith(`${m.href}/`) ? "page" : undefined}
            >
              <Icon name={m.icon} />
              {m.label}
            </Link>
          ))}
        </nav>
        <div className={styles.topRight}>
          {host && (
            <span className={styles.env} title="当前连的是哪套环境">
              <Icon name="server" size={13} />
              {host}
            </span>
          )}
          <Dropdown
            trigger={["click"]}
            placement="bottomRight"
            menu={{
              items: [
                {
                  key: "who",
                  disabled: true,
                  label: (
                    <div style={{ color: "var(--fg)", minWidth: 240 }}>
                      <div style={{ fontWeight: 600 }}>{me.name || me.account}</div>
                      <div style={{ fontSize: 12, color: "var(--fg-3)" }}>
                        「全部密钥」{LEVEL_TEXT[me.key_all]}
                        {perKey ? ` · 另有 ${perKey} 把单独授权` : ""}
                        {me.can_audit ? " · 能看审计" : ""}
                      </div>
                      <div style={{ fontSize: 12, color: "var(--fg-3)" }}>要权限请到用户中心（系统租户的管理员授）</div>
                    </div>
                  ),
                },
                { type: "divider" },
                { key: "logout", icon: <Icon name="logout" size={14} />, label: "退出登录", danger: true },
              ],
              onClick: ({ key }) => {
                if (key === "logout") {
                  qc.clear();
                  void ucLogout();
                }
              },
            }}
          >
            <button type="button" className={styles.meChip} aria-label="我的账号">
              <Avatar name={me.name || me.account} size={26} />
              {me.name || me.account}
              <Tag color={me.key_all === "OWNER" ? "purple" : me.key_all === "WRITE" ? "blue" : undefined} style={{ margin: 0 }}>
                {me.key_all === "NONE" ? (me.can_audit ? "审计" : "单独授权") : LEVEL_TEXT[me.key_all]}
              </Tag>
              <Icon name="down" size={14} />
            </button>
          </Dropdown>
        </div>
      </header>
      <main className={styles.main}>
        <div className="kms-page">{children}</div>
      </main>
    </div>
  );
}
