"use client";

/**
 * coderepo-ui 的骨架（原型 coderepo.html 第二版）：先选实例再看内容。
 *
 *   顶栏   品牌 · 实例切换器（切换器里有「当前实例设置」「接入实例」）· 项目 / 成员 · 我
 *   路由   /i/{实例}/projects、/i/{实例}/members
 *
 * ★ 成员菜单只给对当前实例只读以上的人；项目维护者只看得到「项目」（他能管成员的那些）。
 * ★ 接入实例要「全部实例」读写；实例设置的修改要这个实例的 Owner（弹窗里再置灰）。
 */
import { useQueryClient } from "@tanstack/react-query";
import { Icon } from "@atlas/ui";
import { AppSwitcher, UserAvatar, ucProfileUrl } from "@atlas/shell-ui";
import { atLeast, logout as ucLogout } from "@atlas/web-core";
import { Dropdown, Tag } from "antd";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { LEVEL_TEXT, useCurrentInstance, useInstances } from "@/lib/session";
import type { Me } from "@/lib/types";

import { KindLogo } from "./common";
import { ConnectModal } from "./ConnectModal";
import { SettingsModal } from "./SettingsModal";
import styles from "./shell.module.css";

export function Shell({ me, children }: { me: Me; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  const { data: instances = [] } = useInstances();
  const { id, instance } = useCurrentInstance();
  const [connecting, setConnecting] = useState(false);
  const [settings, setSettings] = useState(false);

  const nav = instance
    ? [
        { href: `/i/${instance.instance_uuid}/projects`, label: "项目", icon: "book" as const },
        ...(atLeast(instance.level, "READ")
          ? [{ href: `/i/${instance.instance_uuid}/members`, label: "成员", icon: "users" as const }]
          : []),
      ]
    : [];

  const switcherItems = [
    ...instances.map((i) => ({
      key: i.instance_uuid,
      label: (
        <div className={styles.instItem}>
          <KindLogo kind={i.kind} size={20} />
          <span className={styles.instName}>{i.name}</span>
          {i.health !== "ok" && <span className={styles.dot} title={i.health_text} />}
          {i.instance_uuid === id && <Icon name="check" size={14} />}
        </div>
      ),
    })),
    ...(instances.length ? [{ type: "divider" as const }] : []),
    ...(instance && atLeast(instance.level, "READ")
      ? [{ key: "__settings", icon: <Icon name="settings" size={14} />, label: "当前实例设置" }]
      : []),
    ...(me.can_connect ? [{ key: "__connect", icon: <Icon name="plus" size={14} />, label: "接入实例" }] : []),
  ];

  return (
    <div className={styles.app}>
      <header className={styles.top}>
        <Link href="/" className={styles.brand}>
          <span className={styles.logo}>
            <Icon name="git" size={15} />
          </span>
          代码仓库
        </Link>
        {(instance || switcherItems.length > 0) && (
          <Dropdown
            trigger={["click"]}
            menu={{
              items: switcherItems,
              onClick: ({ key }) => {
                if (key === "__connect") setConnecting(true);
                else if (key === "__settings") setSettings(true);
                else router.push(`/i/${key}/projects`);
              },
            }}
          >
            <button type="button" className={styles.switcher} title="切换实例">
              {instance ? (
                <>
                  <KindLogo kind={instance.kind} size={20} />
                  <span className={styles.instName}>{instance.name}</span>
                  {instance.health !== "ok" && <span className={styles.dot} title={instance.health_text} />}
                </>
              ) : (
                <span className={styles.instName}>选择实例</span>
              )}
              <Icon name="down" size={14} />
            </button>
          </Dropdown>
        )}
        <nav className={styles.menus} aria-label="一级菜单">
          {nav.map((m) => (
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
          <AppSwitcher current="coderepo" />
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
                      <div style={{ fontWeight: 600 }}>{me.name}</div>
                      <div style={{ fontSize: 12, color: "var(--fg-3)" }}>
                        「全部实例」{LEVEL_TEXT[me.all_level]}
                        {instance ? ` · ${instance.name} ${LEVEL_TEXT[instance.level]}` : ""}
                      </div>
                      <div style={{ fontSize: 12, color: "var(--fg-3)" }}>实例权限请到用户中心申请（数据权限「代码仓库实例」）</div>
                    </div>
                  ),
                },
                { type: "divider" },
                { key: "profile", icon: <Icon name="user" size={14} />, label: "个人中心" },
                { key: "logout", icon: <Icon name="logout" size={14} />, label: "退出登录", danger: true },
              ],
              onClick: ({ key }) => {
                if (key === "profile") window.location.assign(ucProfileUrl());
                if (key === "logout") {
                  qc.clear();
                  void ucLogout();
                }
              },
            }}
          >
            <button type="button" className={styles.meChip} aria-label="我的账号">
              <UserAvatar name={me.name} size={26} />
              {me.name}
              {instance && atLeast(instance.level, "READ") && (
                <Tag color={instance.level === "OWNER" ? "purple" : instance.level === "WRITE" ? "blue" : undefined} style={{ margin: 0 }}>
                  {LEVEL_TEXT[instance.level]}
                </Tag>
              )}
              <Icon name="down" size={14} />
            </button>
          </Dropdown>
        </div>
      </header>
      <main className={styles.main}>
        <div className="cr-page">{children}</div>
      </main>
      <ConnectModal
        open={connecting}
        onClose={() => setConnecting(false)}
        onConnected={(iid) => {
          setConnecting(false);
          router.push(`/i/${iid}/projects`);
        }}
      />
      {instance && <SettingsModal open={settings} instance={instance} onClose={() => setSettings(false)} />}
    </div>
  );
}
