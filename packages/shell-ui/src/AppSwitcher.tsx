"use client";

import { UC_API_BASE, makeHttp, webClient } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";
import { Popover } from "antd";
import { useState, type CSSProperties } from "react";

import { t } from "./i18n";
import { UC_UI_BASE } from "./uc";

export interface SwitcherApp {
  id: string;
  name: string;
  code: string | null;
  icon: string | null;
  home_url: string | null;
}

export interface ExtraApp {
  code: string;
  name: string;
  icon?: string;
  href: string;
}

const uc = makeHttp(webClient(`${UC_API_BASE}/api/v1`));

const myApps = () => uc.get<SwitcherApp[]>("/me/apps").catch(() => [] as SwitcherApp[]);

const tile: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  alignItems: "center",
  gap: 6,
  padding: "12px 4px 10px",
  borderRadius: 10,
  fontSize: 12.5,
  color: "inherit",
  textAlign: "center",
  lineHeight: 1.3,
  textDecoration: "none",
};

function Tile({ name, icon, href, current }: { name: string; icon: string | null; href: string; current: boolean }) {
  return (
    <a
      href={href}
      aria-current={current ? "page" : undefined}
      style={{ ...tile, background: current ? "rgba(99,102,241,.1)" : undefined, fontWeight: current ? 600 : undefined }}
    >
      <span
        aria-hidden
        style={{
          width: 36,
          height: 36,
          borderRadius: 10,
          display: "grid",
          placeItems: "center",
          background: "linear-gradient(135deg,#6366F1,#4F46E5)",
          color: "#fff",
          fontSize: 17,
          fontWeight: 700,
        }}
      >
        {icon || name.slice(0, 1)}
      </span>
      {name}
    </a>
  );
}

export function AppSwitcher({ current, className, extra = [] }: { current: string; className?: string; extra?: ExtraApp[] }) {
  const [open, setOpen] = useState(false);
  const { data = [] } = useQuery({ queryKey: ["shell", "me", "apps"], queryFn: myApps, enabled: open, staleTime: 60_000 });
  const apps = [
    ...data.filter((a) => a.home_url).map((a) => ({ key: a.id, code: a.code, name: a.name, icon: a.icon, href: a.home_url! })),
    ...extra.filter((e) => !data.some((a) => a.code === e.code)).map((e) => ({ key: e.code, icon: null, ...e })),
  ];
  return (
    <Popover
      open={open}
      onOpenChange={setOpen}
      trigger="click"
      placement="bottomRight"
      arrow={false}
      content={
        <div style={{ width: 300, padding: 6 }}>
          <div style={{ fontSize: 11.5, opacity: 0.6, padding: "2px 6px 8px" }}>{t("app.switch")}</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 2 }}>
            <Tile name={t("common.userCenter")} icon={t("app.userCenterMark")} href={`${UC_UI_BASE}/`} current={false} />
            {apps.map((a) => (
              <Tile key={a.key} name={a.name} icon={a.icon} href={a.href} current={a.code === current} />
            ))}
          </div>
        </div>
      }
    >
      <button
        type="button"
        className={className}
        title={t("app.switch")}
        aria-label={t("app.switch")}
        style={className ? undefined : { border: 0, background: "transparent", cursor: "pointer", padding: 6, display: "inline-grid", placeItems: "center" }}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
          {[4, 12, 20].flatMap((y) => [4, 12, 20].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="2" />))}
        </svg>
      </button>
    </Popover>
  );
}
