import { t } from "../i18n";
import type { NodeSpec, ReviewSpec, Step, Structure } from "./types";

export function nodeIds(s: Structure): string[] {
  return s.flow.flatMap((st) => (st.type === "node" ? [st.id] : st.tracks.flatMap((t) => t.nodes)));
}

function tails(step: Step): string[] {
  return step.type === "node" ? [step.id] : step.tracks.map((t) => t.nodes[t.nodes.length - 1]!).filter(Boolean);
}

function heads(step: Step): string[] {
  return step.type === "node" ? [step.id] : step.tracks.map((t) => t.nodes[0]!).filter(Boolean);
}

export function upstreams(s: Structure): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  s.flow.forEach((step, i) => {
    const prev = i > 0 ? tails(s.flow[i - 1]!) : [];
    if (step.type === "node") out[step.id] = prev;
    else
      for (const t of step.tracks)
        t.nodes.forEach((n, j) => {
          out[n] = j === 0 ? prev : [t.nodes[j - 1]!];
        });
  });
  return out;
}

export function downstreams(s: Structure): Record<string, string[]> {
  const out: Record<string, string[]> = Object.fromEntries(nodeIds(s).map((n) => [n, [] as string[]]));
  for (const [n, ups] of Object.entries(upstreams(s))) for (const u of ups) out[u]?.push(n);
  return out;
}

export const roleNames = (s: Structure, keys: string[] | undefined) =>
  (keys ?? []).map((k) => s.roles[k] ?? k).join(t("common.listSeparator"));

export function roleDuties(s: Structure, role: string) {
  const ids = nodeIds(s);
  const name = (n: string) => s.nodes[n]?.name ?? n;
  return {
    exec: ids.filter((n) => s.nodes[n]?.exec_role === role).map(name),
    admit: ids.filter((n) => s.nodes[n]?.admit?.roles.includes(role)).map(name),
    exit: ids.filter((n) => s.nodes[n]?.exit?.roles.includes(role)).map(name),
  };
}

export function summary(s: Structure): string {
  const name = (n: string) => s.nodes[n]?.name ?? n;
  return s.flow
    .map((st) => (st.type === "node" ? name(st.id) : st.tracks.map((t) => t.nodes.map(name).join(" → ")).join(" ∥ ")))
    .join(" → ");
}

function newId(s: Structure): string {
  const used = new Set(Object.keys(s.nodes));
  for (let i = used.size + 1; ; i++) if (!used.has(`n${i}`)) return `n${i}`;
}

function freeName(s: Structure): string {
  const names = new Set(Object.values(s.nodes).map((n) => n.name));
  for (let i = Object.keys(s.nodes).length + 1; ; i++) if (!names.has(t("template.stepN", { number: i }))) return t("template.stepN", { number: i });
}

function blankNode(s: Structure): NodeSpec {
  const role = Object.keys(s.roles)[0] ?? "";
  return { name: freeName(s), instructions: "", exec_role: role, admit: null, exit: { roles: role ? [role] : [], rule: "any" } };
}

const clone = (s: Structure): Structure => JSON.parse(JSON.stringify(s)) as Structure;

export function addNode(s: Structure, at: number): [Structure, string] {
  const out = clone(s);
  const id = newId(out);
  out.nodes[id] = blankNode(out);
  out.flow.splice(at + 1, 0, { type: "node", id });
  return [out, id];
}

export function makeParallel(s: Structure, stepIndex: number): [Structure, string] {
  const out = clone(s);
  const step = out.flow[stepIndex];
  if (!step || step.type !== "node") return [s, ""];
  const id = newId(out);
  out.nodes[id] = blankNode(out);
  out.flow[stepIndex] = { type: "parallel", tracks: [{ nodes: [step.id] }, { nodes: [id] }] };
  return [out, id];
}

export function addTrack(s: Structure, stepIndex: number): [Structure, string] {
  const out = clone(s);
  const step = out.flow[stepIndex];
  if (!step || step.type !== "parallel") return [s, ""];
  const id = newId(out);
  out.nodes[id] = blankNode(out);
  step.tracks.push({ nodes: [id] });
  return [out, id];
}

export function appendToTrack(s: Structure, stepIndex: number, track: number): [Structure, string] {
  const out = clone(s);
  const step = out.flow[stepIndex];
  if (!step || step.type !== "parallel" || !step.tracks[track]) return [s, ""];
  const id = newId(out);
  out.nodes[id] = blankNode(out);
  step.tracks[track]!.nodes.push(id);
  return [out, id];
}

export function removeNode(s: Structure, id: string): Structure {
  const out = clone(s);
  delete out.nodes[id];
  out.flow = out.flow.flatMap((st): Step[] => {
    if (st.type === "node") return st.id === id ? [] : [st];
    const tracks = st.tracks.map((t) => ({ nodes: t.nodes.filter((n) => n !== id) })).filter((t) => t.nodes.length);
    if (tracks.length === 1) return tracks[0]!.nodes.map((n) => ({ type: "node", id: n }));
    return tracks.length ? [{ type: "parallel", tracks }] : [];
  });
  for (const n of heads(out.flow[0] ?? { type: "parallel", tracks: [] })) if (out.nodes[n]) out.nodes[n]!.admit = null;
  return out;
}

export function moveStep(s: Structure, stepIndex: number, delta: -1 | 1): Structure {
  const to = stepIndex + delta;
  if (to < 0 || to >= s.flow.length) return s;
  const out = clone(s);
  const [step] = out.flow.splice(stepIndex, 1);
  out.flow.splice(to, 0, step!);
  for (const n of heads(out.flow[0]!)) if (out.nodes[n]) out.nodes[n]!.admit = null;
  return out;
}

export function updateNode(s: Structure, id: string, patch: Partial<NodeSpec>): Structure {
  const out = clone(s);
  out.nodes[id] = { ...out.nodes[id]!, ...patch };
  return out;
}

export function removeRole(s: Structure, key: string): Structure {
  const out = clone(s);
  delete out.roles[key];
  const strip = (r: ReviewSpec | null) => (r ? { ...r, roles: r.roles.filter((x) => x !== key) } : r);
  for (const n of Object.values(out.nodes)) {
    if (n.exec_role === key) n.exec_role = "";
    n.admit = strip(n.admit);
    n.exit = strip(n.exit)!;
  }
  return out;
}

export function newRoleKey(s: Structure): string {
  for (let i = Object.keys(s.roles).length + 1; ; i++) if (!s.roles[`r${i}`]) return `r${i}`;
}

export function stepOf(s: Structure, id: string): number {
  return s.flow.findIndex((st) => (st.type === "node" ? st.id === id : st.tracks.some((t) => t.nodes.includes(id))));
}

export function ancestors(s: Structure, id: string): string[] {
  const ups = upstreams(s);
  const out: string[] = [];
  let level = ups[id] ?? [];
  while (level.length) {
    const next: string[] = [];
    for (const u of level)
      if (!out.includes(u)) {
        out.push(u);
        next.push(...(ups[u] ?? []));
      }
    level = next;
  }
  return out;
}

export function stepNos(s: Structure): Record<string, number> {
  const out: Record<string, number> = {};
  s.flow.forEach((st, i) => {
    for (const n of st.type === "node" ? [st.id] : st.tracks.flatMap((t) => t.nodes)) out[n] = i + 1;
  });
  return out;
}

export function isRoot(s: Structure, id: string): boolean {
  return (upstreams(s)[id] ?? []).length === 0;
}
