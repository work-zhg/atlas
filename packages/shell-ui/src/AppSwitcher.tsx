"use client";

/**
 * 切换应用：我能访问、登记了入口地址的应用，用户中心放第一个（产品走查 2026-12-17 #12）。
 * 原来只有用户中心的顶栏有这个入口；各应用都放这一个，不各写一份。
 *
 * ★ 数据来自用户中心（GET /api/v1/me/apps，同一个登录态的 Cookie）；点开才取。
 * ★ 入口地址是网关上的其他前端（或外部地址）：整页跳转，不走各应用自己的路由。
 */
import { useQuery } from "@tanstack/react-query";
import { Popover } from "antd";
import { useState, type CSSProperties } from "react";

import { UC_API_BASE, UC_UI_BASE } from "./uc";

export interface SwitcherApp {
  id: string;
  name: string;
  /** 应用编码（atlas、teamflow……）：标出当前所在的应用 */
  code: string | null;
  icon: string | null;
  home_url: string | null;
}

async function myApps(): Promise<SwitcherApp[]> {
  const r = await fetch(`${UC_API_BASE}/api/v1/me/apps`, { credentials: "same-origin" });
  if (!r.ok) return [];
  return (await r.json()) as SwitcherApp[];
}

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

/** current：当前应用的编码（和用户中心里登记的 code 一致），它的格子标成当前所在 */
export function AppSwitcher({ current, className }: { current: string; className?: string }) {
  const [open, setOpen] = useState(false);
  const { data = [] } = useQuery({ queryKey: ["shell", "me", "apps"], queryFn: myApps, enabled: open, staleTime: 60_000 });
  const apps = data.filter((a) => a.home_url);
  return (
    <Popover
      open={open}
      onOpenChange={setOpen}
      trigger="click"
      placement="bottomRight"
      arrow={false}
      content={
        <div style={{ width: 300, padding: 6 }}>
          <div style={{ fontSize: 11.5, opacity: 0.6, padding: "2px 6px 8px" }}>切换应用</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 2 }}>
            <Tile name="用户中心" icon="用" href={`${UC_UI_BASE}/`} current={false} />
            {apps.map((a) => (
              <Tile key={a.id} name={a.name} icon={a.icon} href={a.home_url!} current={a.code === current} />
            ))}
          </div>
          <div style={{ borderTop: "1px solid rgba(0,0,0,.06)", marginTop: 6, paddingTop: 6, textAlign: "center" }}>
            <a href={`${UC_UI_BASE}/me/apps`} style={{ display: "block", padding: 6, fontSize: 13, color: "inherit" }}>
              查看我的全部应用
            </a>
          </div>
        </div>
      }
    >
      <button
        type="button"
        className={className}
        title="切换应用"
        aria-label="切换应用"
        style={className ? undefined : { border: 0, background: "transparent", cursor: "pointer", padding: 6, display: "inline-grid", placeItems: "center" }}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
          {[4, 12, 20].flatMap((y) => [4, 12, 20].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="2" />))}
        </svg>
      </button>
    </Popover>
  );
}
