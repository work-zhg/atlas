import { useEffect, useRef, useState } from "react";

const FRESH_MS = 2000;

export function useElapsed(sinceMs: number, running: boolean): number {
  const anchor = useRef<{ since: number; local: number; offset: number } | null>(null);
  if (anchor.current?.since !== sinceMs) {
    const local = Date.now();
    const behind = local - sinceMs;
    anchor.current = { since: sinceMs, local, offset: behind > FRESH_MS ? behind : 0 };
  }
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, [running]);
  const a = anchor.current;
  return Math.max(0, a.offset + now - a.local);
}
