"use client";

import { PersonAvatar } from "@atlas/ui";
import Link from "next/link";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import { NODE_STATUS, RULE } from "@/lib/format";
import { roleNames, stepNos } from "@/lib/structure";
import type { NodeStatus, Structure } from "@/lib/types";

import { Icon, NodeStatusTag, StepNo } from "./ui";

export interface NodeState {
  status: NodeStatus;
  round: number;
  agent?: string | null;
  people?: { id: string; name: string }[];
  now?: ReactNode;
  mine?: boolean;
}

interface Props {
  structure: Structure;
  states?: Record<string, NodeState>;
  href?: (id: string) => string;
  selected?: string;
  onSelect?: (id: string) => void;
  bad?: Set<string>;
  renderAfterStep?: (stepIndex: number) => ReactNode;
  renderInPar?: (stepIndex: number) => ReactNode;
  renderAfterTrack?: (stepIndex: number, track: number) => ReactNode;
  renderUnderStep?: (stepIndex: number) => ReactNode;
  head?: ReactNode;
}

export function FlowGraph(p: Props) {
  const s = p.structure;
  const no = stepNos(s);
  const box = (id: string) => {
    const n = s.nodes[id];
    if (!n) return null;
    const st = p.states?.[id];
    const color = st ? NODE_STATUS[st.status] : null;
    const body = (
      <>
        <div className="nm">
          <StepNo n={no[id]} status={st?.status} />
          <span className="grow ellipsis">{n.name || t("graph.unnamed")}</span>
          {st && st.round > 1 && <span className="rtag">{t("node.round", { round: st.round })}</span>}
        </div>
        {st ? (
          <>
            <div style={{ marginTop: 6 }}>
              <NodeStatusTag status={st.status} />
            </div>
            <div className="whoexec">
              {st.agent && (
                <span className="who ellipsis" title={t("graph.agent", { agent: st.agent })}>
                  <PersonAvatar name={st.agent} size={16} digital />
                  <span className="ellipsis">{st.agent}</span>
                </span>
              )}
              {(st.people ?? []).map((u) => (
                <span key={u.id} title={u.name}>
                  <PersonAvatar name={u.name} size={16} />
                </span>
              ))}
              {!st.agent && !st.people?.length && <span className="faint">{t("graph.noOne")}</span>}
            </div>
            {st.now && <div className="fnow">{st.now}</div>}
          </>
        ) : (
          <>
            <div className="whoexec">
              <Icon name="bot" size={13} />
              <span className="ellipsis">{t("graph.does", { role: s.roles[n.exec_role] ?? (n.exec_role || t("graph.notChosen")) })}</span>
            </div>
            <div className="rv">
              {n.admit && (
                <span className="rtag admit" title={t("graph.admitNote")}>
                  {t("graph.admit", { state: roleNames(s, n.admit.roles) || "—" })}
                </span>
              )}
              <span className="rtag exit" title={t("graph.exitNote", { rule: RULE[n.exit?.rule ?? "any"] })}>
                {t("graph.exit", { state: roleNames(s, n.exit?.roles) || "—" })}
              </span>
            </div>
          </>
        )}
      </>
    );
    const cls = `fnode ${st ? "live" : ""} ${st?.mine ? "mine" : ""} ${p.selected === id ? "on" : ""} ${p.bad?.has(id) ? "bad" : ""}`;
    const style = color ? { borderColor: color.color + "66", background: `color-mix(in srgb, ${color.bg} 45%, var(--bg-1))` } : undefined;
    if (p.href)
      return (
        <Link key={id} href={p.href(id)} className={cls} style={style}>
          {body}
        </Link>
      );
    return (
      <div key={id} className={cls} style={style} onClick={() => p.onSelect?.(id)}>
        {body}
      </div>
    );
  };

  return (
    <div className="flow">
      {p.head}
      {s.flow.map((step, i) => (
        <span key={i} style={{ display: "contents" }}>
          {i > 0 && <span className="arrow" />}
          <span style={{ display: "flex", flexDirection: "column", alignItems: "center", flex: "none" }}>
            {step.type === "node" ? (
              box(step.id)
            ) : (
              <div className="par">
                <span className="plabel">{t("graph.parallel")}</span>
                {step.tracks.map((t, ti) => (
                  <div key={ti} className="track">
                    {t.nodes.map((id, j) => (
                      <span key={id} style={{ display: "contents" }}>
                        {j > 0 && <span className="arrow" />}
                        {box(id)}
                      </span>
                    ))}
                    {p.renderAfterTrack?.(i, ti)}
                  </div>
                ))}
                {p.renderInPar?.(i)}
              </div>
            )}
            {p.renderUnderStep?.(i)}
          </span>
          {p.renderAfterStep?.(i)}
        </span>
      ))}
    </div>
  );
}
