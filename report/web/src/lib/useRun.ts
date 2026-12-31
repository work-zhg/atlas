import { useRef, useState } from "react";

import { api } from "./api";
import type { RanOut, SourceIn } from "./types";

export interface Ran {
  source: string;
  askedAt: string;
  result: RanOut | null;
  error: unknown;
}

export const sourceKey = ({ origin, conn_uuid, query }: SourceIn) => JSON.stringify([origin, conn_uuid ?? null, query]);

export function useRun() {
  const [ran, setRan] = useState<Ran | null>(null);
  const [running, setRunning] = useState(false);
  const turn = useRef(0);

  const run = async (source: SourceIn): Promise<Ran> => {
    const mine = ++turn.current;
    const asked = { source: sourceKey(source), askedAt: new Date().toISOString() };
    setRunning(true);
    const found: Ran = await api.post("/datasets/run", source).then(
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
