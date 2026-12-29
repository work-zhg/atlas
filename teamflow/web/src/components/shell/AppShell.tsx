"use client";

import { useQueryClient } from "@tanstack/react-query";
import { BellOutlined } from "@ant-design/icons";
import { App, Badge, Dropdown, Input, Modal, Popover } from "antd";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { t } from "@/i18n";
import { Icon, type IconName } from "@/components/ui";
import { AppSwitcher, UserAvatar, ucProfileUrl, useLanguageMenu } from "@atlas/shell-ui";
import { errorText, LoadMore, PAGE_SIZE, SiderButton, SiderMask, useDebounced, useSider } from "@atlas/ui";
import { ApiError, goLogin, logout } from "@atlas/web-core";
import { api } from "@/lib/api";
import { ago, LEVEL, STAGE } from "@/lib/format";
import { useMarket, useMe, useNotifications, useProcess, useProjects, useTeams, useTodos } from "@/lib/queries";
import { useCan, useCurrentTeam } from "@/lib/team";
import type { Team } from "@/lib/types";

import styles from "./shell.module.css";

const MIN_KEY = "teamflow.sider.min";

type PlatformId = "projects" | "team" | "market";
const PLATFORMS: { id: PlatformId; label: string; icon: IconName; href: string }[] = [
  { id: "projects", label: t("common.projects"), icon: "layers", href: "/projects" },
  { id: "team", label: t("shell.team"), icon: "users", href: "/team" },
  { id: "market", label: t("market.title"), icon: "grid", href: "/market" },
];

export const MARKET_CATEGORIES: { key: string; label: string; icon: IconName }[] = [
  { key: "all", label: t("common.all"), icon: "grid" },
  { key: "rd", label: t("category.rd"), icon: "terminal" },
  { key: "content", label: t("common.content"), icon: "pencil" },
  { key: "legal", label: t("category.legal"), icon: "shield" },
  { key: "data", label: t("category.data"), icon: "layers" },
];

function platformOf(path: string): PlatformId | null {
  if (path.startsWith("/projects") || path.startsWith("/flows")) return "projects";
  if (path.startsWith("/team")) return "team";
  if (path.startsWith("/market")) return "market";
  return null;
}

const isWide = (p: string) => /^\/flows\/[^/]+\/n\//.test(p) || /^\/team\/templates\/[^/]+/.test(p) || /^\/market\/[^/]+\/edit/.test(p);

interface Item {
  href: string;
  label: string;
  icon: IconName;
  on: boolean;
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { error } = useMe();

  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) goLogin();
  }, [error]);

  const sider = useSider(MIN_KEY, isWide(pathname));
  const current = platformOf(pathname);

  return (
    <div className={styles.app}>
      <header className={styles.top}>
        {current && <SiderButton sider={sider} />}
        <Link href="/projects" className={styles.brand}>
          <span className={styles.logo}>T</span>
          <span className={styles.brandName}>AI TeamFlow</span>
        </Link>
        <TeamSwitch />
        <nav className={styles.platforms} aria-label={t("shell.platform")}>
          {PLATFORMS.map((p) => (
            <Link key={p.id} href={p.href} className={styles.platform} aria-current={p.id === current ? "page" : undefined}>
              <Icon name={p.icon} size={16} />
              {p.label}
            </Link>
          ))}
        </nav>
        <div className={styles.topRight}>
          <AppSwitcher current="teamflow" className={styles.iconBtn} />
          <Bell />
          <MeMenu />
        </div>
      </header>
      <div className={styles.body}>
        <SiderMask sider={sider} />
        <Sider platform={current} min={sider.min} onToggle={sider.toggle} />
        <main className={styles.main}>{children}</main>
      </div>
    </div>
  );
}

function Sider({ platform, min, onToggle }: { platform: PlatformId | null; min: boolean; onToggle: () => void }) {
  const pathname = usePathname();
  const can = useCan();
  const flowId = pathname.match(/^\/flows\/([^/]+)/)?.[1];
  const flow = useProcess(flowId);
  const projectId = pathname.match(/^\/projects\/([^/]+)/)?.[1] ?? flow.data?.project_id;
  const cat = useSearchParams().get("cat");
  const market = useMarket("all", platform === "market");

  let items: Item[] = [];
  if (platform === "projects" && projectId) {
    const cfg = pathname === `/projects/${projectId}/config`;
    items = [
      { href: `/projects/${projectId}`, label: t("flow.all"), icon: "share", on: !cfg },
      { href: `/projects/${projectId}/config`, label: t("shell.config"), icon: "sliders", on: cfg },
    ];
  } else if (platform === "team") {
    items = [
      { href: "/team", label: t("shell.members"), icon: "users", on: pathname === "/team" },
      ...(can.configFlow
        ? [{ href: "/team/templates", label: t("template.title"), icon: "list" as IconName, on: pathname.startsWith("/team/templates") }]
        : []),
      ...(can.configTeam ? [{ href: "/team/settings", label: t("shell.teamSettings"), icon: "cog" as IconName, on: pathname === "/team/settings" }] : []),
    ];
  } else if (platform === "market") {
    const onList = pathname === "/market";
    const all = market.data?.items ?? [];
    const count = (key: string) => (key === "all" ? all.length : all.filter((t) => t.category === key).length);
    items = MARKET_CATEGORIES.filter((c) => c.key === "all" || market.data?.maintainer || count(c.key) > 0).map((c) => ({
      href: c.key === "all" ? "/market" : `/market?cat=${c.key}`,
      label: market.data ? `${c.label} ${count(c.key)}` : c.label,
      icon: c.icon,
      on: onList && (cat ?? "all") === c.key,
    }));
  }

  if (!items.length && platform !== "projects") return null;
  return (
    <aside className={`${styles.sider} ${min ? styles.siderMin : ""}`}>
      <div className={styles.siderTop}>
        {items.map((it) => (
          <Link key={it.href} href={it.href} className={styles.item} aria-current={it.on ? "page" : undefined} title={it.label}>
            <Icon name={it.icon} size={16} />
            <span className={styles.label}>{it.label}</span>
          </Link>
        ))}
      </div>
      {platform === "projects" && !min ? <ProjectList current={projectId} /> : <div className={styles.spacer} />}
      <div className={styles.siderFoot}>
        <button type="button" className={styles.item} onClick={onToggle} title={min ? t("common.expandMenu") : t("common.collapseMenu")}>
          <Icon name={min ? "right" : "left"} size={16} />
          <span className={styles.label}>{t("common.collapse")}</span>
        </button>
      </div>
    </aside>
  );
}

function ProjectList({ current }: { current: string | undefined }) {
  const pathname = usePathname();
  const { team } = useCurrentTeam();
  const can = useCan();
  const { data: projects } = useProjects(team?.id);
  const [creating, setCreating] = useState(false);
  const tail = pathname.endsWith("/config") ? "/config" : "";
  const list = (projects ?? []).filter((p) => p.status === "active");
  return (
    <div className={styles.hist}>
      <div className={styles.histHead}>
        <span>{t("shell.projects", { name: team?.name ?? "—" })}</span>
        {can.configFlow && (
          <button type="button" className={styles.iconBtn} title={t("project.new")} onClick={() => setCreating(true)}>
            <Icon name="plus" size={14} />
          </button>
        )}
      </div>
      {list.map((p) => (
        <Link
          key={p.id}
          href={`/projects/${p.id}${tail}`}
          className={styles.histItem}
          aria-current={p.id === current ? "page" : undefined}
          title={p.description ?? p.name}
        >
          <Icon name="layers" size={14} />
          <span className={styles.histTitle}>{p.name}</span>
          {!!p.todos && <span className={styles.badge} title={t("shell.waitingYou")}>{p.todos}</span>}
        </Link>
      ))}
      {projects && !list.length && (
        <div className="xs faint" style={{ padding: "8px 10px" }}>
          {t("shell.noProjects", { more: can.configFlow ? "" : t("shell.waitAdminCreate") })}
        </div>
      )}
      {creating && team && <NewProjectModal team={team} onClose={() => setCreating(false)} />}
    </div>
  );
}

function TeamSwitch() {
  const { team, loading, setTeam, error } = useCurrentTeam();
  const [keyword, setKeyword] = useState("");
  const q = useDebounced(keyword.trim(), 300);
  const teams = useTeams(q);
  const list = teams.data?.data ?? [];
  const total = teams.data?.total ?? 0;
  const searchable = !!keyword || total > PAGE_SIZE;
  const can = useCan();
  const router = useRouter();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <Dropdown
        trigger={["click"]}
        onOpenChange={(open) => !open && setKeyword("")}
        popupRender={(menu) => (
          <div className={styles.teamMenu}>
            {searchable && (
              <Input
                autoFocus
                allowClear
                size="small"
                placeholder={t("shell.findTeam")}
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                onKeyDown={(e) => e.stopPropagation()}
              />
            )}
            {searchable && !teams.isFetching && !list.length && <div className="xs faint">{t("shell.noSuchTeam")}</div>}
            {menu}
            {total > list.length && <div className="xs faint">{t("shell.moreTeams", { count: total - list.length })}</div>}
          </div>
        )}
        menu={{
          style: { boxShadow: "none" },
          items: [
            ...list.map((t) => ({
              key: t.id,
              label: (
                <div className="row" style={{ minWidth: 220 }}>
                  <span className="grow">{t.name}</span>
                  <span className="xs faint">{LEVEL[t.my_level ?? "NONE"].label}</span>
                </div>
              ),
            })),
            ...(can.createTeam ? [{ type: "divider" as const }, { key: "__new", icon: <Icon name="plus" size={14} />, label: t("team.new") }] : []),
          ],
          selectedKeys: team ? [team.id] : [],
          onClick: ({ key }) => {
            if (key === "__new") return setCreating(true);
            setTeam(key);
            router.push("/projects");
          },
        }}
      >
        <button type="button" className={styles.team}>
          <Icon name="users" size={14} />
          <span className={styles.teamName}>{team?.name ?? (loading ? "…" : error ? t("shell.teamsFailed") : t("shell.noTeams"))}</span>
          <Icon name="down" size={14} />
        </button>
      </Dropdown>
      {creating && <NewTeamModal onClose={() => setCreating(false)} onCreated={(t) => setTeam(t.id)} />}
    </>
  );
}

function Bell() {
  const notices = useNotifications();
  const unread = notices.data?.pages[0]?.unread ?? 0;
  const todos = useTodos();
  const qc = useQueryClient();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const readAll = async () => {
    await api.post("/notifications/read", {});
    await qc.invalidateQueries({ queryKey: ["notifications"] });
  };
  const items = notices.data?.pages.flatMap((p) => p.items) ?? [];
  const mine = todos.data ?? [];
  const body = (
    <div style={{ width: 360, maxWidth: "calc(100vw - 48px)", maxHeight: 480, overflowY: "auto" }}>
      {mine.length > 0 && (
        <>
          <div className="row" style={{ padding: "2px 4px 6px" }}>
            <b>{t("shell.todo")}</b>
            <span className="xs faint">{mine.length}</span>
          </div>
          {mine.map((one) => (
            <div
              key={one.process_id + one.node_id + one.kind}
              className="row"
              style={{ alignItems: "flex-start", padding: "8px 4px", borderTop: "1px solid var(--tf-line-soft)", cursor: "pointer" }}
              onClick={() => {
                setOpen(false);
                router.push(`/flows/${one.process_id}/n/${one.node_id}`);
              }}
            >
              <span className="rtag exit" style={{ marginTop: 2 }}>
                {t("shell.stageReview", { stage: STAGE[one.kind] })}
              </span>
              <div className="grow">
                <div className="sm">{t("shell.nodeWaits", { name: one.node_name })}</div>
                <div className="xs faint">
                  {one.process_code} {one.process_title} · {ago(one.since)}
                </div>
              </div>
            </div>
          ))}
          <div style={{ height: 10 }} />
        </>
      )}
      <div className="row" style={{ padding: "2px 4px 8px" }}>
        <b>{t("shell.activity")}</b>
        <span className="sp" />
        {unread > 0 && (
          <a className="xs" onClick={() => void readAll()}>
            {t("shell.markAllRead")}
          </a>
        )}
      </div>
      {items.length ? (
        items.map((n) => (
          <div
            key={n.id}
            className="row"
            style={{ alignItems: "flex-start", padding: "8px 4px", borderTop: "1px solid var(--tf-line-soft)", cursor: n.link ? "pointer" : undefined }}
            onClick={() => {
              if (!n.read) void api.post("/notifications/read", { ids: [n.id] }).then(() => qc.invalidateQueries({ queryKey: ["notifications"] }));
              if (n.link) {
                setOpen(false);
                router.push(n.link);
              }
            }}
          >
            <span style={{ width: 7, height: 7, borderRadius: "50%", marginTop: 7, flex: "none", background: n.read ? "transparent" : "var(--warning)" }} />
            <div className="grow">
              <div className="sm">{n.text}</div>
              <div className="xs faint">{ago(n.at)}</div>
            </div>
          </div>
        ))
      ) : (
        <div className="sm muted" style={{ padding: "16px 4px" }}>
          {t("shell.noActivity")}
        </div>
      )}
      <LoadMore query={notices} />
    </div>
  );
  return (
    <Popover content={body} trigger="click" placement="bottomRight" open={open} onOpenChange={setOpen}>
      <button type="button" className={styles.iconBtn} style={{ width: 32, height: 32 }} title={t("shell.todoAndActivity")}>
        <Badge count={mine.length || unread} size="small" offset={[2, -2]} color={mine.length ? undefined : "#94a3b8"}>
          <BellOutlined style={{ fontSize: 17 }} />
        </Badge>
      </button>
    </Popover>
  );
}

function MeMenu() {
  const { data: me } = useMe();
  const operator = me?.market === "maintain";
  const languages = useLanguageMenu();
  const qc = useQueryClient();
  const router = useRouter();
  return (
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
                {operator && <div style={{ fontSize: 12, color: "var(--fg-3)" }}>{t("shell.operator")}</div>}
              </div>
            ),
          },
          { type: "divider" },
          { key: "me", icon: <Icon name="user" size={14} />, label: t("common.profile") },
          ...(operator ? [{ key: "jobs", icon: <Icon name="clock" size={14} />, label: t("job.title") }] : []),
          ...languages,
          { key: "logout", icon: <Icon name="logout" size={14} />, label: t("common.signOut") },
        ],
        onClick: ({ key }) => {
          if (key === "me") window.location.assign(ucProfileUrl());
          if (key === "jobs") router.push("/jobs");
          if (key === "logout") {
            qc.clear();
            void logout();
          }
        },
      }}
    >
      <button type="button" className={styles.me} title={me?.name ?? t("shell.me")} aria-label={t("common.myAccount")}>
        <UserAvatar name={me?.name ?? ""} />
      </button>
    </Dropdown>
  );
}

export function NewTeamModal({ onClose, onCreated }: { onClose: () => void; onCreated: (t: Team) => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [busy, setBusy] = useState(false);
  const ok = async () => {
    setBusy(true);
    try {
      const t = await api.post("/teams", { name: name.trim(), description: desc.trim() || null });
      await qc.invalidateQueries({ queryKey: ["teams"] });
      onCreated(t);
      onClose();
      router.push("/team");
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title={t("team.new")} onCancel={onClose} onOk={ok} okText={t("common.create")} confirmLoading={busy} okButtonProps={{ disabled: !name.trim() }}>
      <div className="col" style={{ gap: 12 }}>
        <div>
          <div className="sm" style={{ marginBottom: 6 }}>{t("team.name")}</div>
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} placeholder={t("team.nameExample")} />
          <div className="xs faint" style={{ marginTop: 4 }}>{t("team.nameUnique")}</div>
        </div>
        <div>
          <div className="sm" style={{ marginBottom: 6 }}>{t("team.descriptionOptional")}</div>
          <Input value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={200} placeholder={t("team.descriptionHint")} />
        </div>
        <div className="banner info">
          <Icon name="shield" size={15} />
          <div>{t("team.youAreAdmin")}</div>
        </div>
      </div>
    </Modal>
  );
}

export function NewProjectModal({ team, onClose }: { team: Team; onClose: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [busy, setBusy] = useState(false);
  const ok = async () => {
    setBusy(true);
    try {
      const p = await api.post(`/teams/${team.id}/projects`, { name: name.trim(), description: desc.trim() || null });
      await qc.invalidateQueries({ queryKey: ["team", team.id, "projects"] });
      onClose();
      router.push(`/projects/${p.id}/config`);
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title={t("project.newTitle", { name: team.name })} onCancel={onClose} onOk={ok} okText={t("common.create")} confirmLoading={busy} okButtonProps={{ disabled: !name.trim() }}>
      <div className="col" style={{ gap: 12 }}>
        <div>
          <div className="sm" style={{ marginBottom: 6 }}>{t("project.name")}</div>
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} />
          <div className="xs faint" style={{ marginTop: 4 }}>{t("project.nameUnique")}</div>
        </div>
        <div>
          <div className="sm" style={{ marginBottom: 6 }}>{t("team.descriptionOptional")}</div>
          <Input value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={200} placeholder={t("project.descriptionHint")} />
        </div>
        <div className="xs muted">{t("project.afterCreate")}</div>
      </div>
    </Modal>
  );
}
