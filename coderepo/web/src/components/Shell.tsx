"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Icon } from "@atlas/ui";
import { AppSwitcher, UserAvatar, ucProfileUrl, useLanguageMenu } from "@atlas/shell-ui";
import { atLeast, logout as ucLogout } from "@atlas/web-core";
import { Dropdown, Tag } from "antd";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { t } from "@/i18n";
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
  const languages = useLanguageMenu();
  const [connecting, setConnecting] = useState(false);
  const [settings, setSettings] = useState(false);

  const nav = instance
    ? [
        { href: `/i/${instance.instance_uuid}/projects`, label: t("common.projects"), icon: "book" as const },
        ...(atLeast(instance.level, "READ")
          ? [{ href: `/i/${instance.instance_uuid}/members`, label: t("common.members"), icon: "users" as const }]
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
      ? [{ key: "__settings", icon: <Icon name="settings" size={14} />, label: t("shell.currentSettings") }]
      : []),
    ...(me.can_connect ? [{ key: "__connect", icon: <Icon name="plus" size={14} />, label: t("instance.connect") }] : []),
  ];

  return (
    <div className={styles.app}>
      <header className={styles.top}>
        <Link href="/" className={styles.brand}>
          <span className={styles.logo}>
            <Icon name="git" size={15} />
          </span>
          <span className={styles.brandName}>{t("common.codeRepo")}</span>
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
            <button type="button" className={styles.switcher} title={t("shell.switchInstance")}>
              {instance ? (
                <>
                  <KindLogo kind={instance.kind} size={20} />
                  <span className={styles.instName}>{instance.name}</span>
                  {instance.health !== "ok" && <span className={styles.dot} title={instance.health_text} />}
                </>
              ) : (
                <span className={styles.instName}>{t("shell.chooseInstance")}</span>
              )}
              <Icon name="down" size={14} />
            </button>
          </Dropdown>
        )}
        <nav className={styles.menus} aria-label={t("shell.topMenu")}>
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
                        {t("shell.allLevel", { level: LEVEL_TEXT[me.all_level] })}
                        {instance ? ` · ${instance.name} ${LEVEL_TEXT[instance.level]}` : ""}
                      </div>
                      <div style={{ fontSize: 12, color: "var(--fg-3)" }}>{t("shell.applyNote")}</div>
                    </div>
                  ),
                },
                { type: "divider" },
                { key: "profile", icon: <Icon name="user" size={14} />, label: t("common.profile") },
                ...languages,
                { key: "logout", icon: <Icon name="logout" size={14} />, label: t("common.signOut"), danger: true },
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
            <button type="button" className={styles.meChip} aria-label={t("common.myAccount")}>
              <UserAvatar name={me.name} size={26} />
              <span className={styles.meName}>{me.name}</span>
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
