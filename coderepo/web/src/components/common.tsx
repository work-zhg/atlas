"use client";

import { Icon, type IconName, PersonAvatar } from "@atlas/ui";
import { Tag, Tooltip } from "antd";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import { KIND_LOOK } from "@/lib/format";
import type { HostKind, Subject } from "@/lib/types";

export function Who({ s, size = 28, sub }: { s: Subject; size?: number; sub?: ReactNode }) {
  return (
    <div className="cr-who">
      <PersonAvatar name={s.name} digital={s.kind === "digital"} size={size} />
      <div style={{ minWidth: 0 }}>
        <div className="n">
          {s.name}
          {s.kind === "digital" && (
            <Tag color="blue" style={{ margin: 0 }}>
              {t("common.digitalEmployee")}
            </Tag>
          )}
          {!s.active && (
            <Tag color="error" style={{ margin: 0 }}>
              {t("member.left")}
            </Tag>
          )}
        </div>
        <div className="s">{sub ?? (s.kind === "digital" ? t("member.ownerIs", { owner: s.owner_name ?? s.owner_uid ?? "—" }) : (s.email ?? s.dept ?? s.account))}</div>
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

export function Hint({ tone, children }: { tone: "ok" | "warn" | "bad"; children: ReactNode }) {
  const icon: IconName = tone === "ok" ? "checkCircle" : "alert";
  return (
    <div className="cr-hint" data-tone={tone}>
      <Icon name={icon} size={14} />
      <span>{children}</span>
    </div>
  );
}

export function Tip({ title, children }: { title?: string; children: ReactNode }) {
  return title ? (
    <Tooltip title={title}>
      <span>{children}</span>
    </Tooltip>
  ) : (
    <>{children}</>
  );
}
