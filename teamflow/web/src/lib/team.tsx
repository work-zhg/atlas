"use client";

/**
 * 当前团队：项目、团队两个一级菜单都按它显示（顶栏的团队切换）。
 *
 * ★ 记在本机，按 id 取；没记过、归档了、看不到了就用能看的第一个。进某个项目或流程的页面时跟着
 *   切到它所属的团队。
 * ★ 团队级别、操作码一起给出能不能做某类事（只负责「看不到」，后端接口会再判一次）。
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { atLeast } from "./format";
import { useMe, useTeam, useTeams } from "./queries";
import type { Level, Me, Team } from "./types";

const KEY = "teamflow.team";

interface TeamState {
  /** 没有 = 我不在任何团队里（loading 结束之后） */
  team: Team | undefined;
  setTeam: (id: string) => void;
  loading: boolean;
}

const Ctx = createContext<TeamState | null>(null);

export function TeamProvider({ children }: { children: ReactNode }) {
  const first = useTeams();
  const [picked, setPicked] = useState<string>();
  useEffect(() => setPicked(localStorage.getItem(KEY) ?? undefined), []);
  const chosen = useTeam(picked);
  const setTeam = useCallback((id: string) => {
    localStorage.setItem(KEY, id);
    setPicked(id);
  }, []);
  const usable = chosen.data?.status === "active" ? chosen.data : undefined;
  const loading = first.isPending || (!!picked && chosen.isPending);
  const team = loading ? undefined : (usable ?? first.data?.data[0]);
  const value = useMemo(() => ({ team, setTeam, loading }), [team, setTeam, loading]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useCurrentTeam(): TeamState {
  const c = useContext(Ctx);
  if (!c) throw new Error("缺少 <TeamProvider>");
  return c;
}

/** 看某个团队的东西时，把当前团队切过去 */
export function useFollowTeam(teamId: string | undefined) {
  const { team, setTeam } = useCurrentTeam();
  const active = useTeam(teamId).data?.status === "active";
  useEffect(() => {
    if (teamId && active && team && team.id !== teamId) setTeam(teamId);
  }, [teamId, active, team, setTeam]);
}

/** 能不能做：操作码 ∧ 团队级别（和后端 access/control.py 的 Action 一致） */
export function can(me: Me | undefined, level: Level | null | undefined) {
  const ops = new Set(me?.operations ?? []);
  return {
    configTeam: ops.has("team:config") && atLeast(level, "OWNER"),
    configFlow: ops.has("flow:config") && atLeast(level, "OWNER"),
    run: ops.has("process:run") && atLeast(level, "WRITE"),
    view: ops.has("process:view") && atLeast(level, "READ"),
    createTeam: ops.has("team:create"),
  };
}

export function useCan() {
  const { data: me } = useMe();
  const { team } = useCurrentTeam();
  return can(me, team?.my_level);
}
