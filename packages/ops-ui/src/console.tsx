"use client";

import { ConsoleFrame, type ConsoleLink, type ConsoleMenu } from "@atlas/shell-ui";
import { ErrorBox, useLocalizedTitle } from "@atlas/ui";
import { ApiError, loginUrl, logout } from "@atlas/web-core";
import { Result, Spin } from "antd";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { t } from "./i18n";
import { opsUrl } from "./links";
import { consoleOf, CONSOLES, isAllowed, type NavPage, visibleMenus } from "./nav";
import { access, systemName, useMe, useSystems } from "./session";
import type { Me, SystemInfo } from "./types";

const waiting = <Spin style={{ display: "block", marginTop: 120 }} />;

const isUnder = (href: string, path: string) => path === href || path.startsWith(`${href}/`);

const linkTo = (page: NavPage, site: string): ConsoleLink =>
  page.system === site ? { href: page.href } : { href: opsUrl(page.system, page.href), outside: true };

export function OpsShell({ site, children }: { site: string; children: ReactNode }) {
  const { data: me, error } = useMe();
  const systems = useSystems(!!me);
  useLocalizedTitle(consoleOf(site).title);
  const unauth = error instanceof ApiError && error.status === 401;

  useEffect(() => {
    if (unauth) window.location.assign(loginUrl());
  }, [unauth]);

  if (error instanceof ApiError && error.code === "NOT_OPERATOR") {
    return (
      <Result
        status="403"
        title={t("console.notOpened", { title: consoleOf(site).title })}
        subTitle={t("console.askToOpen")}
        extra={<a onClick={() => void logout()}>{t("common.switchAccount")}</a>}
      />
    );
  }
  if (!unauth && (error || systems.error)) return <ErrorBox error={error ?? systems.error} />;
  if (!me || !systems.data) return waiting;
  return (
    <Console site={site} me={me} systems={systems.data}>
      {children}
    </Console>
  );
}

function Console({ site, me, systems, children }: { site: string; me: Me; systems: SystemInfo[]; children: ReactNode }) {
  const path = usePathname();
  const acc = access(me, systems);
  const own = consoleOf(site);
  const menus = visibleMenus(own, acc, systems);
  const at = own.menus.flatMap((m) => m.pages).find((p) => p.system === site && isUnder(p.href, path));
  const denied = at && !isAllowed(at, acc, systems);
  const deployed = systems.some((s) => s.code === site);

  const shown: ConsoleMenu[] = menus.map((m) => ({
    label: m.label,
    icon: m.icon,
    pages: m.pages.map((p) => ({ ...linkTo(p, site), label: p.label, icon: p.icon, current: p === at })),
  }));
  const home = menus[0]?.pages[0];
  const others = CONSOLES.flatMap((c) => {
    const first = visibleMenus(c, acc, systems)[0]?.pages[0];
    return first ? [{ code: c.id, name: c.title, href: opsUrl(first.system, first.href) }] : [];
  });

  return (
    <ConsoleFrame
      app={own.id}
      title={own.title}
      icon={own.icon}
      home={home ? linkTo(home, site) : { href: "/" }}
      menus={shown}
      user={{ name: me.user.name }}
      extraApps={others}
    >
      {!deployed ? (
        <Result status="404" title={t("console.notDeployed", { system: systemName(systems, site) })} />
      ) : denied || !home ? (
        <Result status="403" title={t("common.noAccess")} subTitle={t("console.askToGrant")} />
      ) : (
        children
      )}
    </ConsoleFrame>
  );
}

export function OpsHome({ site }: { site: string }) {
  const router = useRouter();
  const { data: me } = useMe();
  const { data: systems } = useSystems();
  const pages = me && systems ? visibleMenus(consoleOf(site), access(me, systems), systems).flatMap((m) => m.pages) : [];
  const first = pages.find((p) => p.system === site) ?? pages[0];
  const target = first && linkTo(first, site);
  const href = target?.href;
  const outside = !!target?.outside;
  useEffect(() => {
    if (!href) return;
    if (outside) window.location.replace(href);
    else router.replace(href);
  }, [href, outside, router]);
  return null;
}
