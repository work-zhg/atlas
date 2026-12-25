"use client";

import { avatarText, Icon } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Dropdown, Popover } from "antd";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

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
  const [min, setMin] = useState(false);
  useEffect(() => setMin(localStorage.getItem(MIN_KEY) === "1"), []);

  const platforms = visiblePlatforms(access);
  const current = itemOf(pathname)?.platform ?? platforms[0]!;
  const items = visibleItems(current, access);

  function toggle() {
    setMin((v) => {
      localStorage.setItem(MIN_KEY, v ? "0" : "1");
      return !v;
    });
  }

  async function logout() {
    await authApi.post("/auth/logout");
    qc.clear();
    router.replace("/login");
  }

  return (
    <div className={styles.app}>
      <header className={styles.top}>
        <Link href={platformHome(platforms[0]!, access)} className={styles.brand}>
          <span className={styles.logo}>A</span>用户中心
        </Link>
        <nav className={styles.platforms} aria-label="一级菜单">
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
                { key: "/me", icon: <Icon name="user" size={14} />, label: "个人中心" },
                { type: "divider" },
                { key: "logout", icon: <Icon name="logout" size={14} />, label: "退出登录", danger: true },
              ],
              onClick: ({ key }) => (key === "logout" ? void logout() : router.push(key)),
            }}
          >
            <button type="button" className={styles.me} title={me.user.name} aria-label="我的账号">
              {avatarText(me.user.name)}
            </button>
          </Dropdown>
        </div>
      </header>

      <div className={styles.body}>
        <aside className={`${styles.sider} ${min ? styles.siderMin : ""}`} aria-label={`${current.label}菜单`}>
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
            <button type="button" className={styles.item} onClick={toggle} title={min ? "展开菜单" : "收起菜单"}>
              <Icon name={min ? "right" : "left"} />
              <span className={styles.label}>收起</span>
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
          <div className={styles.switcherHead}>切换应用</div>
          <div className={styles.apps}>
            <span className={styles.appTile} aria-current="page">
              <AppIcon app={{ icon: null, name: "用" }} size={36} />
              用户中心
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
      <button type="button" className={styles.iconBtn} title="切换应用" aria-label="切换应用">
        <Icon name="waffle" size={18} />
      </button>
    </Popover>
  );
}
