"use client";

import { useLanguageMenu } from "@atlas/shell-ui";
import { avatarText, Icon, SiderButton, SiderMask, useSider } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Dropdown, Popover } from "antd";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { t } from "@/i18n";
import { AppIcon } from "@/components/common";
import { api, authApi } from "@/lib/api";
import type { Me } from "@/lib/types";

import { accessOf, itemOf, platformHome, visibleItems, visiblePlatforms } from "./nav";
import styles from "./shell.module.css";

const MIN_KEY = "uc.sider.min";

export function AppShell({ me, children }: { me: Me; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  const access = accessOf(me);
  const languages = useLanguageMenu();
  const sider = useSider(MIN_KEY);
  const { min } = sider;

  const platforms = visiblePlatforms(access);
  const current = itemOf(pathname)?.platform ?? platforms[0]!;
  const items = visibleItems(current, access);

  async function logout() {
    await authApi.post("/auth/logout");
    qc.clear();
    router.replace("/login");
  }

  return (
    <div className={styles.app}>
      <header className={styles.top}>
        <SiderButton sider={sider} />
        <Link href={platformHome(platforms[0]!, access)} className={styles.brand}>
          <span className={styles.logo}>A</span>
          <span className={styles.brandName}>{t("common.userCenter")}</span>
        </Link>
        <nav className={styles.platforms} aria-label={t("shell.topMenu")}>
          {platforms.map((p) => (
            <Link key={p.id} href={platformHome(p, access)} className={styles.platform} aria-current={p.id === current.id ? "page" : undefined}>
              <Icon name={p.icon} />
              {p.label}
            </Link>
          ))}
        </nav>
        <div className={styles.topRight}>
          <AppSwitcher />
          <Dropdown
            trigger={["click"]}
            placement="bottomRight"
            menu={{
              items: [
                {
                  key: "who",
                  disabled: true,
                  label: (
                    <div style={{ color: "var(--fg)", minWidth: 200 }}>
                      <div style={{ fontWeight: 600 }}>{me.user.name}</div>
                      <div style={{ fontSize: 12, color: "var(--fg-3)" }}>
                        {[me.user.account, me.user.dept_path.at(-1), me.tenant.name].filter(Boolean).join(" · ")}
                      </div>
                    </div>
                  ),
                },
                { type: "divider" },
                { key: "/me", icon: <Icon name="user" size={14} />, label: t("common.profile") },
                ...languages,
                { type: "divider" },
                { key: "logout", icon: <Icon name="logout" size={14} />, label: t("common.signOut"), danger: true },
              ],
              onClick: ({ key }) => {
                if (key === "logout") void logout();
                else if (key.startsWith("/")) router.push(key);
              },
            }}
          >
            <button type="button" className={styles.me} title={me.user.name} aria-label={t("common.myAccount")}>
              {avatarText(me.user.name)}
            </button>
          </Dropdown>
        </div>
      </header>

      <div className={styles.body}>
        <SiderMask sider={sider} />
        <aside className={`${styles.sider} ${min ? styles.siderMin : ""}`} aria-label={t("shell.sideMenu", { label: current.label })}>
          <div className={styles.siderTop}>
            {items.map((it) => (
              <Link key={it.href} href={it.href} className={styles.item} aria-current={it.match(pathname) ? "page" : undefined} title={it.label}>
                <Icon name={it.icon} />
                <span className={styles.label}>{it.label}</span>
              </Link>
            ))}
          </div>
          <div className={styles.spacer} />
          <div className={styles.siderFoot}>
            <button type="button" className={styles.item} onClick={sider.toggle} title={min ? t("common.expandMenu") : t("common.collapseMenu")}>
              <Icon name={min ? "right" : "left"} />
              <span className={styles.label}>{t("common.collapse")}</span>
            </button>
          </div>
        </aside>
        <main className={styles.main}>{children}</main>
      </div>
    </div>
  );
}

function AppSwitcher() {
  const [open, setOpen] = useState(false);
  const { data = [] } = useQuery({ queryKey: ["me", "apps"], queryFn: () => api.get("/me/apps"), enabled: open, staleTime: 60_000 });
  const apps = data.filter((a) => a.home_url);
  return (
    <Popover
      open={open}
      onOpenChange={setOpen}
      trigger="click"
      placement="bottomRight"
      arrow={false}
      content={
        <div className={styles.switcher}>
          <div className={styles.switcherHead}>{t("shell.switchApp")}</div>
          <div className={styles.apps}>
            <span className={styles.appTile} aria-current="page">
              <AppIcon app={{ icon: null, name: t("shell.userCenterMark") }} size={36} />
              {t("common.userCenter")}
            </span>
            {apps.map((a) => (
              <a key={a.id} href={a.home_url!} className={styles.appTile}>
                <AppIcon app={a} size={36} />
                {a.name}
              </a>
            ))}
          </div>
        </div>
      }
    >
      <button type="button" className={styles.iconBtn} title={t("shell.switchApp")} aria-label={t("shell.switchApp")}>
        <Icon name="waffle" size={18} />
      </button>
    </Popover>
  );
}
