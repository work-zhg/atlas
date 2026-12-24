/**
 * 能不能做某类事 = 有这个操作码，而且在这个团队里的级别够。只负责「看不到」，后端接口会再判一次。
 * 和后端 access/policy.py 的 ActionPolicy 一样：两边都跑 teamflow/testdata/flow-cases.json。
 */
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
