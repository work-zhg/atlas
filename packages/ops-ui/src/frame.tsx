"use client";

/**
 * 运营应用的外壳：顶栏 + 左侧菜单（可收缩）+ 内容区。运营中心和各系统的运营应用同一个样子。
 *
 * ★ 品牌处点开能切到别的运营应用：只列这个人有权限的系统（模块级别只读以上）。
 * ★ 品牌旁的「平台」标签 + 环境名：和给企业用的页面长得像，靠这两处提醒「这里改的是整个平台」。
 * ★ 收起状态记在本机（localStorage），各应用同源，共用一份。
 */
import { useQueryClient } from "@tanstack/react-query";
import { Dropdown } from "antd";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { Icon, type IconName } from "@atlas/ui";
import { logout as ucLogout } from "@atlas/web-core";

import { SystemIcon } from "./common";
import { OPSCENTER, opsUrl } from "./links";
import { access, useSystems } from "./session";
import styles from "./shell.module.css";
import type { Me } from "./types";

const MIN_KEY = "ops.sider.min";

export interface NavLink {
  href: string;
  icon: IconName;
  label: string;
}

/** 当前路径在不在这个菜单下：/tenants/xxx 也算「/tenants」 */
export const isUnder = (href: string, path: string) => path === href || path.startsWith(`${href}/`);

export interface FrameProps {
  me: Me;
  /** 哪个应用：系统编码，运营中心自己是 opscenter */
  system: string;
  title: string;
  /** 顶部的一级菜单；只有一组菜单的应用不给 */
  groups?: (NavLink & { current: boolean })[];
  /** 左侧菜单 */
  items: NavLink[];
  /** 左侧菜单下面的列表（进行中的操作、已接入的应用），收起时不显示 */
  side?: ReactNode;
  children: ReactNode;
}

export function Frame({ me, system, title, groups = [], items, side, children }: FrameProps) {
  const pathname = usePathname();
  const qc = useQueryClient();
  const [min, setMin] = useState(false);
  const [host, setHost] = useState("");
  useEffect(() => {
    setMin(localStorage.getItem(MIN_KEY) === "1");
    setHost(window.location.host);
  }, []);
  const granted = me.modules.filter((m) => m.level !== "NONE").length;

  function toggle() {
    localStorage.setItem(MIN_KEY, min ? "0" : "1");
    setMin(!min);
  }

  async function logout() {
    qc.clear();
    await ucLogout();
  }

  return (
    <div className={styles.app}>
      <header className={styles.top}>
        <Switcher me={me} system={system} title={title} />
        <nav className={styles.platforms} aria-label="一级菜单">
          {groups.map((g) => (
            <Link key={g.label} href={g.href} className={styles.platform} aria-current={g.current ? "page" : undefined}>
              <Icon name={g.icon} />
              {g.label}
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
                    <div style={{ color: "var(--fg)", minWidth: 220 }}>
                      <div style={{ fontWeight: 600 }}>{me.user.name}</div>
                      <div style={{ fontSize: 12, color: "var(--fg-3)" }}>
                        系统租户 · 能进 {granted} 个模块{me.can_audit ? " · 运营审计" : ""}
                      </div>
                      <div style={{ fontSize: 12, color: "var(--fg-3)" }}>改密码、要权限请到用户中心</div>
                    </div>
                  ),
                },
                { type: "divider" },
                { key: "logout", icon: <Icon name="logout" size={14} />, label: "退出登录", danger: true, onClick: () => void logout() },
              ],
            }}
          >
            <button type="button" className={styles.meChip} aria-label="我的账号">
              <span className={styles.avatar}>{me.user.name.slice(-1)}</span>
              {me.user.name}
              <span className={styles.role}>{granted} 个模块</span>
              <Icon name="down" size={14} />
            </button>
          </Dropdown>
        </div>
      </header>

      <div className={styles.body}>
        <aside className={`${styles.sider} ${min ? styles.siderMin : ""}`} aria-label={`${title}菜单`}>
          <div className={styles.siderTop}>
            {items.map((it) => (
              <Link key={it.href} href={it.href} className={styles.item} aria-current={isUnder(it.href, pathname) ? "page" : undefined} title={it.label}>
                <Icon name={it.icon} />
                <span className={styles.label}>{it.label}</span>
              </Link>
            ))}
          </div>
          {min || !side ? <div className={styles.spacer} /> : side}
          <div className={styles.siderFoot}>
            <button type="button" className={styles.item} onClick={toggle} title={min ? "展开菜单" : "收起菜单"}>
              <Icon name={min ? "right" : "left"} />
              <span className={styles.label}>收起</span>
            </button>
          </div>
        </aside>
        <main className={styles.main}>
          <div className="ops-page">{children}</div>
        </main>
      </div>
    </div>
  );
}

/** 当前是哪个应用；点开切到别的 */
function Switcher({ me, system, title }: { me: Me; system: string; title: string }) {
  const { data: systems = [] } = useSystems();
  const acc = access(me, systems);
  const others = systems.filter((s) => s.code !== OPSCENTER && acc.read(s.module));
  const entry = (code: string, label: string) => ({
    key: code,
    icon: <SystemIcon code={code} size={20} />,
    label: <a href={opsUrl(code)}>{label}</a>,
  });
  return (
    <Dropdown
      trigger={["click"]}
      menu={{
        selectedKeys: [system],
        items: [entry(OPSCENTER, "运营中心"), ...(others.length ? [{ type: "divider" as const }] : []), ...others.map((s) => entry(s.code, s.name))],
      }}
    >
      <button type="button" className={styles.brand} aria-label="切换运营应用">
        <span className={styles.logo}>A</span>
        {title}
        <span className={styles.brandTag} title="管的是整个平台：所有租户">
          平台
        </span>
        <Icon name="down" size={14} />
      </button>
    </Dropdown>
  );
}

/** 左侧菜单下面的列表：一行一个，点了直达 */
export function SideList({ head, items }: { head: string; items: { key: string; href: string; icon: ReactNode; name: string; tag?: { text: string; tone: "danger" | "primary" | "plain" } }[] }) {
  const pathname = usePathname();
  if (!items.length) return <div className={styles.spacer} />;
  return (
    <div className={styles.list}>
      <div className={styles.listHead}>{head}</div>
      {items.map((it) => (
        <Link key={it.key} href={it.href} className={styles.listItem} aria-current={pathname === it.href ? "page" : undefined}>
          {it.icon}
          <span className={styles.listName}>{it.name}</span>
          {it.tag && (
            <span className={styles.listTag} data-tone={it.tag.tone}>
              {it.tag.text}
            </span>
          )}
        </Link>
      ))}
    </div>
  );
}
