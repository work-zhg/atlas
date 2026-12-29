import { t } from "@/i18n";
import type { MgGrant, MgKey, MgPrice } from "@/api/model-gateway";

export function fmtTokens(n: number | null | undefined): string {
  if (n == null) return "—";
  if (n >= 1_000_000 && n % 1_000_000 === 0) return `${n / 1_000_000}M`;
  if (n >= 1024 && n % 1024 === 0) return `${n / 1024}k`;
  if (n >= 1000) return `${Math.round(n / 1000)}k`;
  return String(n);
}

export function money(v: string | number | null | undefined, digits = 2): string {
  if (v == null || v === "") return "—";
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  const d = n !== 0 && Math.abs(n) < 0.01 ? 4 : digits;
  return `¥${n.toFixed(d)}`;
}

export function priceText(p: MgPrice): string {
  const [i, c, o] = [Number(p.input), Number(p.cache_hit), Number(p.output)];
  if (!i && !c && !o) return t("model.free");
  return `¥${i} / ¥${o}${c ? t("model.cacheHitPrice", { price: c }) : ""}`;
}

export function grantLabel(g: MgGrant): string {
  const name = g.subject_name || g.subject_id;
  return g.subject_type === "dept" ? `${name}${g.include_sub ? t("model.includesSub") : ""}` : name;
}

export function keyExpired(k: Pick<MgKey, "expires_at">): boolean {
  return !!k.expires_at && new Date(k.expires_at).getTime() < Date.now();
}

const base = (gatewayUrl: string | null) => (gatewayUrl || t("model.gatewayUnknown")).replace(/\/+$/, "");

export type SnippetKind = "claude-code" | "universal" | "anthropic" | "openai";

export const FORMAT_HINT =
  t("model.formatHint");

export function snippet(kind: SnippetKind, gatewayUrl: string | null, model: string, key = "$MODEL_API_KEY"): string {
  const b = base(gatewayUrl);
  if (kind === "claude-code") {
    return [`export ANTHROPIC_BASE_URL=${b}/universal`, `export ANTHROPIC_AUTH_TOKEN=${key}`, `export ANTHROPIC_MODEL=${model}`, "claude"].join("\n");
  }
  if (kind === "openai") {
    return [
      `curl ${b}/v1/chat/completions \\`,
      `  -H "Authorization: Bearer ${key}" \\`,
      `  -H "Content-Type: application/json" \\`,
      `  -d '{"model": "${model}", "messages": [{"role": "user", "content": "${t("sample.hello")}"}]}'`,
    ].join("\n");
  }
  return [
    `curl ${b}${kind === "universal" ? "/universal" : ""}/v1/messages \\`,
    `  -H "x-api-key: ${key}" \\`,
    `  -H "anthropic-version: 2023-06-01" \\`,
    `  -H "Content-Type: application/json" \\`,
    `  -d '{"model": "${model}", "max_tokens": 1024, "messages": [{"role": "user", "content": "${t("sample.hello")}"}]}'`,
  ].join("\n");
}
