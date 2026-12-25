import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const ROOTS = [
  { dir: join(import.meta.dirname, "..", "src"), label: "src" },
  { dir: join(import.meta.dirname, "..", "..", "..", "packages", "chat-ui", "src"), label: "packages/chat-ui/src" },
  { dir: join(import.meta.dirname, "..", "..", "..", "packages", "appconfig-ui", "src"), label: "packages/appconfig-ui/src" },
  { dir: join(import.meta.dirname, "..", "..", "..", "packages", "jobs-ui", "src"), label: "packages/jobs-ui/src" },
];

const FORBIDDEN: { pattern: RegExp; api: string; hint: string }[] = [
  {
    pattern: /(?<!typeof\s)\bcrypto\.randomUUID\s*\(/,
    api: "crypto.randomUUID()",
    hint: "用 lib/id 的 randomId() / newIdempotencyKey()",
  },
  {
    pattern: /\bcrypto\.subtle\b/,
    api: "crypto.subtle",
    hint: "安全上下文才有；http 下为 undefined",
  },
  {
    pattern: /\bnavigator\.clipboard\b/,
    api: "navigator.clipboard",
    hint: "需要回落到 document.execCommand('copy') 或提示用户手动复制",
  },
];

const ALLOWLIST = new Set(["lib/id.ts", "lib/clipboard.ts"]);

function* walk(dir: string): Generator<string> {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) yield* walk(full);
    else if (/\.(ts|tsx)$/.test(entry)) yield full;
  }
}

let failed = 0;
for (const { dir, label } of ROOTS)
for (const file of walk(dir)) {
  const rel = relative(dir, file).replaceAll("\\", "/");
  if (ALLOWLIST.has(rel)) continue;

  const lines = readFileSync(file, "utf8").split("\n");
  lines.forEach((line, i) => {
    if (line.trimStart().startsWith("//") || line.trimStart().startsWith("*")) return;
    for (const { pattern, api, hint } of FORBIDDEN) {
      if (pattern.test(line)) {
        console.error(`✗ ${label}/${rel}:${i + 1}  ${api} 只在安全上下文（HTTPS/localhost）可用`);
        console.error(`    ${hint}`);
        console.error(`    ${line.trim()}`);
        failed += 1;
      }
    }
  });
}

if (failed > 0) {
  console.error(`\n共 ${failed} 处。http 下这些调用会抛 TypeError，而症状不指向真因。`);
  process.exit(1);
}
console.log("✓ 未发现裸用安全上下文 API");
