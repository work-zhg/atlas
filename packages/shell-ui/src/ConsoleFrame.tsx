"use client";

import { Icon, type IconName, SiderButton, SiderMask, useSider } from "@atlas/ui";
import { logout as ucLogout } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { Dropdown } from "antd";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { t } from "./i18n";
import { AppSwitcher, type ExtraApp } from "./AppSwitcher";
import styles from "./frame.module.css";
import { useLanguageMenu } from "./language";
import { ucProfileUrl } from "./uc";
import { UserAvatar } from "./UserAvatar";

const MIN_KEY = "atlas.sider.min";

export interface ConsoleLink {
  href: string;
  outside?: boolean;
}

export interface ConsolePage extends ConsoleLink {
  label: string;
  icon: IconName;
  current?: boolean;
}

export interface ConsoleMenu {
  label: string;
  icon: IconName;
  pages: ConsolePage[];
}

export interface ConsoleFrameProps {
  app: string;
  title: string;
  icon: IconName;
  home: ConsoleLink;
  menus: ConsoleMenu[];
  user: { name: string; detail?: string };
  extraApps?: ExtraApp[];
  bare?: boolean;
  children: ReactNode;
}

function Go({ to, children, ...rest }: { to: ConsoleLink; className?: string; title?: string; "aria-current"?: "page"; children: ReactNode }) {
  return to.outside ? (
    <a href={to.href} {...rest}>
      {children}
    </a>
  ) : (
    <Link href={to.href} {...rest}>
      {children}
    </Link>
  );
}

export function ConsoleFrame({ app, title, icon, home, menus, user, extraApps, bare, children }: ConsoleFrameProps) {
  const path = usePathname();
  const qc = useQueryClient();
  const sider = useSider(MIN_KEY);
  const { min } = sider;
  const language = useLanguageMenu();

  const isCurrent = (p: ConsolePage) => p.current ?? (!p.outside && (path === p.href || path.startsWith(`${p.href}/`)));
  const active = menus.find((m) => m.pages.some(isCurrent));
  const hasSider = !!active && active.pages.length > 1;
  const tabs = menus.filter((m) => m.label !== title);

  async function logout() {
    qc.clear();
    await ucLogout();
  }

  return (
    <div className={styles.app}>
      <header className={styles.top}>
        {hasSider && <SiderButton sider={sider} />}
        <Go to={home} className={styles.brand}>
          <span className={styles.logo}>
            <Icon name={icon} size={15} />
          </span>
          <span className={styles.brandName}>{title}</span>
        </Go>
        <nav className={styles.menus} aria-label={t("menu.top")}>
          {tabs.map((m) => (
            <Go key={m.label} to={m.pages[0]!} className={styles.menu} aria-current={m === active ? "page" : undefined}>
              <Icon name={m.icon} />
              {m.label}
            </Go>
          ))}
        </nav>
        <div className={styles.topRight}>
          <AppSwitcher current={app} extra={extraApps} className={styles.iconBtn} />
          <Dropdown
            trigger={["click"]}
            placement="bottomRight"
            menu={{
              items: [
                {
                  key: "who",
                  disabled: true,
                  label: (
                    <div className={styles.who}>
                      {user.name}
                      {user.detail && <div className={styles.whoSub}>{user.detail}</div>}
                    </div>
                  ),
                },
                { type: "divider" },
                { key: "profile", icon: <Icon name="user" size={14} />, label: t("common.profile") },
                ...language,
                { key: "logout", icon: <Icon name="logout" size={14} />, label: t("common.signOut") },
              ],
              onClick: ({ key }) => {
                if (key === "profile") window.location.assign(ucProfileUrl());
                if (key === "logout") void logout();
              },
            }}
          >
            <button type="button" className={styles.me} title={user.name} aria-label={t("common.myAccount")}>
              <UserAvatar name={user.name} />
            </button>
          </Dropdown>
        </div>
      </header>
      <div className={styles.body}>
        <SiderMask sider={sider} />
        {hasSider && (
          <aside className={`${styles.sider} ${min ? styles.siderMin : ""}`} aria-label={t("menu.side", { label: active.label })}>
            <div className={styles.siderTop}>
              {active.pages.map((p) => (
                <Go key={p.href} to={p} className={styles.item} title={p.label} aria-current={isCurrent(p) ? "page" : undefined}>
                  <Icon name={p.icon} />
                  <span className={styles.label}>{p.label}</span>
                </Go>
              ))}
            </div>
            <div className={styles.siderFoot}>
              <button type="button" className={styles.item} onClick={sider.toggle} title={min ? t("common.expandMenu") : t("common.collapseMenu")}>
                <Icon name={min ? "right" : "left"} />
                <span className={styles.label}>{t("common.collapse")}</span>
              </button>
            </div>
          </aside>
        )}
        {bare ? (
          children
        ) : (
          <main className={styles.main}>
            <div className={styles.page}>{children}</div>
          </main>
        )}
      </div>
    </div>
  );
}
