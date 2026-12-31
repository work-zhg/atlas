"use client";

import type { Engine, RuleRunOut } from "@atlas/api-types/monitoring";
import { useRef, useState } from "react";

import { api } from "./api";

export interface Ran {
  engine: Engine;
  query: string;
  askedAt: string;
  result: RuleRunOut | null;
  error: unknown;
}

export function useRun() {
  const [ran, setRan] = useState<Ran | null>(null);
  const [running, setRunning] = useState(false);
  const turn = useRef(0);

  const run = async (engine: Engine, query: string): Promise<Ran> => {
    const mine = ++turn.current;
    const asked = { engine, query, askedAt: new Date().toISOString() };
    setRunning(true);
    const found: Ran = await api.post("/rules/run", { engine, query }).then(
      (result) => ({ ...asked, result, error: null }),
      (error: unknown) => ({ ...asked, result: null, error }),
    );
    if (mine === turn.current) {
      setRan(found);
      setRunning(false);
    }
    return found;
  };

  const clear = () => {
    turn.current += 1;
    setRan(null);
    setRunning(false);
  };

  return { ran, running, run, clear };
}
