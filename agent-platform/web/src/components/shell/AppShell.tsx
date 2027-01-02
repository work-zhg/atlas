"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Dropdown } from "antd";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Icon, SiderButton, SiderMask, useSider } from "@atlas/ui";
import { logout as ucLogout } from "@atlas/web-core";

import { t } from "@/i18n";
import { useGwMe, useGwServices } from "@/api/mcp-gateway";
import { useMgMe } from "@/api/model-gateway";
import { useUnread } from "@/api/notifications";
import { useSkills, useSkMe } from "@/api/skill-app";
import { openThreadSearch, ThreadHistory } from "@/features/chat/ThreadHistory";
import { CredentialNav } from "@/features/credentials/CredentialNav";
import { isFailing } from "@/features/mcp/status";
import { Bell } from "@/features/notifications/Bell";
import { needsMe } from "@/features/skills/status";
import { can, useMe } from "@/lib/session";

import { AppSwitcher, UserAvatar, ucProfileUrl, useLanguageMenu } from "@atlas/shell-ui";

import { isEditorPath, PLATFORMS, platformHome, platformOf, visibleItems, type Access } from "./nav";
import styles from "./shell.module.css";

const MIN_KEY = "atlas.sider.min";

const BARE = (p: string) => p.startsWith("/files/") || p.startsWith("/browser/") || p === "/login";

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  const { data: me } = useMe();
  const { data: sk } = useSkMe();
  const { data: gw } = useGwMe();
  const { data: mg } = useMgMe();
  const languages = useLanguageMenu();
  const chats = can(me, "chat:use");
  const { data: news } = useUnread(chats && !BARE(pathname));
  const current = platformOf(pathname);
  const skills = useSkills(!!sk && current === "skills").data?.skills ?? [];
  const services = useGwServices(!!gw?.can_manage && current === "mcp").data ?? [];
  const access: Access = {
    me,
    sk,
    gw,
    mg,
    tasksWaiting: news?.tasks_waiting,
    skillsForMe: skills.filter(needsMe).length,
    skillsToReview: skills.filter((one) => one.draft?.stage === "in_review").length,
    servicesFailing: services.filter(isFailing).length,
  };

  const inEditor = isEditorPath(pathname);
  const sider = useSider(MIN_KEY, inEditor);
  const { min, expand } = sider;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey) return;
      const key = e.key.toLowerCase();
      if (key === "k" && !e.shiftKey) {
        e.preventDefault();
        if (platformOf(pathname) !== "ai" || isEditorPath(pathname)) router.push("/");
        expand();
        openThreadSearch();
      } else if (key === "o" && e.shiftKey) {
        e.preventDefault();
        router.push("/");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router, pathname, expand]);

  if (BARE(pathname)) return <div className={styles.bare}>{children}</div>;

  const platforms = PLATFORMS.filter((p) => p.visible(access));
  const primary = platforms.filter((p) => !p.primary || p.primary(access) || p.id === current);
  const more = platforms.filter((p) => !primary.includes(p));
  const platform = PLATFORMS.find((p) => p.id === current)!;
  const items = visibleItems(platform, access);
  const hasSider = items.length > 1 || current === "ai" || current === "cred";

  async function logout() {
    qc.clear();
    await ucLogout();
  }

  return (
    <div className={styles.app}>
      <header className={styles.top}>
        {hasSider && <SiderButton sider={sider} />}
        <Link href="/" className={styles.brand}>
          <span className={styles.logo}>A</span>
          <span className={styles.brandName}>Atlas</span>
        </Link>
        <nav className={styles.platforms} aria-label={t("nav.platform")}>
          {primary.map((p) => (
            <Link
              key={p.id}
              href={platformHome(p, access)}
              className={styles.platform}
              aria-current={p.id === current ? "page" : undefined}
            >
              <Icon name={p.icon} size={16} />
              {p.label}
            </Link>
          ))}
          {more.length > 0 && (
            <Dropdown
              trigger={["click"]}
              menu={{
                items: more.map((p) => ({ key: p.id, icon: <Icon name={p.icon} size={14} />, label: p.label })),
                onClick: ({ key }) => {
                  const p = more.find((x) => x.id === key);
                  if (p) router.push(platformHome(p, access));
                },
              }}
            >
              <button type="button" className={styles.platform} style={{ border: 0, background: "none", cursor: "pointer" }}>
                {t("common.more")}
                <Icon name="down" size={13} />
              </button>
            </Dropdown>
          )}
        </nav>
        <div className={styles.topRight}>
          {chats && <Bell unread={news?.unread ?? 0} className={styles.iconBtn} />}
          <AppSwitcher current="atlas" className={styles.iconBtn} />
          <Dropdown
            trigger={["click"]}
            placement="bottomRight"
            menu={{
              items: [
                {
                  key: "who",
                  disabled: true,
                  label: (
                    <div style={{ color: "var(--fg)", minWidth: 180 }}>
                      <div style={{ fontWeight: 600 }}>{me?.name ?? "—"}</div>
                      <div style={{ fontSize: 12, color: "var(--fg-3)" }}>
                        {[me?.account, me?.dept].filter(Boolean).join(" · ")}
                      </div>
                    </div>
                  ),
                },
                { type: "divider" },
                { key: "profile", icon: <Icon name="user" size={14} />, label: t("common.profile") },
                { key: "me", icon: <Icon name="spark" size={14} />, label: t("me.personalization") },
                ...languages,
                { key: "logout", icon: <Icon name="logout" size={14} />, label: t("common.signOut") },
              ],
              onClick: ({ key }) => {
                if (key === "profile") window.location.assign(ucProfileUrl());
                if (key === "me") router.push("/me");
                if (key === "logout") void logout();
              },
            }}
          >
            <button type="button" className={styles.me} title={me?.name ?? t("nav.me")} aria-label={t("common.myAccount")}>
              <UserAvatar name={me?.name ?? ""} />
            </button>
          </Dropdown>
        </div>
      </header>

      <div className={styles.body}>
        <SiderMask sider={sider} />
        {hasSider && (
        <aside className={`${styles.sider} ${min ? styles.siderMin : ""}`} aria-label={t("nav.menuOf", { label: platform.label })}>
          <div className={styles.siderTop}>
            {current === "ai" && (
              <Link href="/" className={styles.newChat} title={t("nav.newChatHint")}>
                <Icon name="plus" size={16} />
                <span className={styles.label}>{t("common.newChat")}</span>
              </Link>
            )}
            {items.map((it) => {
              const badge = it.badge?.(access);
              return (
                <Link
                  key={it.href}
                  href={it.href}
                  className={styles.item}
                  aria-current={it.match(pathname) ? "page" : undefined}
                  title={it.label}
                >
                  <Icon name={it.icon} size={16} />
                  <span className={styles.label}>{it.label}</span>
                  {!!badge && (
                    <span className={styles.badge} aria-label={t("nav.waitingCount", { count: badge })}>
                      {badge}
                    </span>
                  )}
                </Link>
              );
            })}
          </div>
          {current === "ai" && !min && <ThreadHistory />}
          {current === "cred" && <CredentialNav />}
          {(current !== "ai" || min) && <div className={styles.spacer} />}
          <div className={styles.siderFoot}>
            <button type="button" className={styles.item} onClick={sider.toggle} title={min ? t("common.expandMenu") : t("common.collapseMenu")}>
              <Icon name={min ? "right" : "left"} size={16} />
              <span className={styles.label}>{t("common.collapse")}</span>
            </button>
          </div>
        </aside>
        )}
        <main className={styles.main}>{children}</main>
      </div>
    </div>
  );
}
