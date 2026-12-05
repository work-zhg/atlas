"use client";

/** coderepo-ui 各页共用的小件：页头、错误、头像、成员单元格、实例标志、提示。样子对着原型
 *  agent-platform/doc/prototype/coderepo.html。 */
import { Alert, Tag, Tooltip } from "antd";
import type { ReactNode } from "react";

import { ApiError } from "@/lib/api";
import { KIND_LOOK } from "@/lib/format";
import type { HostKind, Subject } from "@/lib/types";

import { Icon, type IconName } from "./Icon";

export function PageHead({ title, sub, extra }: { title: ReactNode; sub?: ReactNode; extra?: ReactNode }) {
  return (
    <div className="cr-page-head">
      <div className="cr-grow">
        <h1>{title}</h1>
        {sub && <div className="sub">{sub}</div>}
      </div>
      {extra}
    </div>
  );
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return String(e);
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return <Alert type="error" showIcon message={errorText(error)} style={{ marginBottom: 16 }} />;
}

const COLORS = ["#6366f1", "#0ea5e9", "#f59e0b", "#10b981", "#ec4899", "#8b5cf6", "#14b8a6", "#ef4444"];
const colorOf = (s: string) => COLORS[[...s].reduce((a, c) => a + c.charCodeAt(0), 0) % COLORS.length]!;

/** 人：圆形头像（中文名取第一个字）；数字员工：方形机器人 */
export function Avatar({ name, digital, size = 28 }: { name: string; digital?: boolean; size?: number }) {
  if (digital) {
    return (
      <span className="cr-avatar" data-sq="1" style={{ width: size, height: size, background: "#0ea5e9" }} aria-hidden>
        <Icon name="bot" size={Math.round(size * 0.55)} />
      </span>
    );
  }
  return (
    <span
      className="cr-avatar"
      style={{ width: size, height: size, fontSize: Math.round(size * 0.44), background: colorOf(name) }}
      aria-hidden
    >
      {/^[\x00-\x7f]+$/.test(name) ? name.slice(0, 1).toUpperCase() : name.slice(0, 1)}
    </span>
  );
}

/** 成员单元格：头像、名字、数字员工 / 已离职标签，下面一行写所有者或邮箱 */
export function Who({ s, size = 28, sub }: { s: Subject; size?: number; sub?: ReactNode }) {
  return (
    <div className="cr-who">
      <Avatar name={s.name} digital={s.kind === "digital"} size={size} />
      <div style={{ minWidth: 0 }}>
        <div className="n">
          {s.name}
          {s.kind === "digital" && (
            <Tag color="blue" style={{ margin: 0 }}>
              数字员工
            </Tag>
          )}
          {!s.active && (
            <Tag color="error" style={{ margin: 0 }}>
              已离职
            </Tag>
          )}
        </div>
        <div className="s">{sub ?? (s.kind === "digital" ? `所有者 ${s.owner_name ?? s.owner_uid ?? "—"}` : (s.email ?? s.dept ?? s.account))}</div>
      </div>
    </div>
  );
}

export function KindLogo({ kind, size = 22 }: { kind: HostKind; size?: number }) {
  const look = KIND_LOOK[kind];
  return (
    <span
      className="cr-ilogo"
      style={{ width: size, height: size, borderRadius: Math.round(size * 0.27), background: look.color, fontSize: Math.round(size * 0.42) }}
      aria-hidden
    >
      {look.logo}
    </span>
  );
}

/** 一句提示（绿：可以做；黄：要当心；红：有问题） */
export function Hint({ tone, children }: { tone: "ok" | "warn" | "bad"; children: ReactNode }) {
  const icon: IconName = tone === "ok" ? "checkCircle" : "alert";
  return (
    <div className="cr-hint" data-tone={tone}>
      <Icon name={icon} size={14} />
      <span>{children}</span>
    </div>
  );
}

/** 置灰的按钮外面包一层：悬停说明为什么不能点 */
export function Tip({ title, children }: { title?: string; children: ReactNode }) {
  return title ? (
    <Tooltip title={title}>
      <span>{children}</span>
    </Tooltip>
  ) : (
    <>{children}</>
  );
}
