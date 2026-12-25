"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { can } from "./access";
import { useMe, useTeam, useTeams } from "./queries";
import type { Team } from "./types";

const KEY = "teamflow.team";

interface TeamState {
  team: Team | undefined;
  error: unknown;
  retry: () => void;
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
  const error = team ? null : first.error;
  const { refetch } = first;
  const retry = useCallback(() => void refetch(), [refetch]);
  const value = useMemo(() => ({ team, setTeam, loading, error, retry }), [team, setTeam, loading, error, retry]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useCurrentTeam(): TeamState {
  const c = useContext(Ctx);
  if (!c) throw new Error("缺少 <TeamProvider>");
  return c;
}

export function useFollowTeam(teamId: string | undefined) {
  const { team, setTeam } = useCurrentTeam();
  const active = useTeam(teamId).data?.status === "active";
  useEffect(() => {
    if (teamId && active && team && team.id !== teamId) setTeam(teamId);
  }, [teamId, active, team, setTeam]);
}

export function useCan() {
  const { data: me } = useMe();
  const { team } = useCurrentTeam();
  return can(me, team?.my_level);
}
