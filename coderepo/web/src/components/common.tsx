"use client";

/** coderepo-ui 各页共用的小件：错误、头像、成员单元格、实例标志、提示。样子对着原型
 *  agent-platform/doc/prototype/coderepo.html。 */
import { errorText, Icon, type IconName, PersonAvatar } from "@atlas/ui";
import { Alert, Tag, Tooltip } from "antd";
import type { ReactNode } from "react";

import { KIND_LOOK } from "@/lib/format";
import type { HostKind, Subject } from "@/lib/types";


export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return <Alert type="error" showIcon message={errorText(error)} style={{ marginBottom: 16 }} />;
}

/** 成员单元格：头像、名字、数字员工 / 已离职标签，下面一行写所有者或邮箱 */
export function Who({ s, size = 28, sub }: { s: Subject; size?: number; sub?: ReactNode }) {
  return (
    <div className="cr-who">
      <PersonAvatar name={s.name} digital={s.kind === "digital"} size={size} />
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
