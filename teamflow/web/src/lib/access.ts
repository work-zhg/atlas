import { atLeast } from "@atlas/web-core";
import type { Level, Me } from "./types";

export function can(me: Pick<Me, "operations"> | undefined, level: Level | null | undefined) {
  const ops = new Set(me?.operations ?? []);
  return {
    configTeam: ops.has("team:config") && atLeast(level, "OWNER"),
    configFlow: ops.has("flow:config") && atLeast(level, "OWNER"),
    run: ops.has("process:run") && atLeast(level, "WRITE"),
    view: ops.has("process:view") && atLeast(level, "READ"),
    createTeam: ops.has("team:create"),
  };
}
