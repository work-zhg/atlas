import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
export const ts = createRequire(path.join(ROOT, "packages/ui/package.json"))("typescript");

export const CHINESE = /[一-鿿\u3001-\u303f\uff01-\uff5e]/;
const KEY = /^[a-z][A-Za-z0-9]*(\.[a-z][A-Za-z0-9]*)+$/;
const HOSTS = ["packages/*", "*/web", "*/ops-web", "*/ops-web/*", "agent-platform/mobile"];
const K = ts.SyntaxKind;

export function packages() {
  const listed = execFileSync(
    "git",
    ["ls-files", "--cached", "--others", "--exclude-standard", ...HOSTS.map((at) => `:(glob)${at}/package.json`)],
    { cwd: ROOT, encoding: "utf8" },
  );
  return listed.split("\n").filter(Boolean).sort().map((file) => ({
    name: JSON.parse(readFileSync(path.join(ROOT, file), "utf8")).name,
    dir: path.dirname(file),
  }));
}

export function sources(dir) {
  const listed = execFileSync("git", ["ls-files", "-z", "--cached", "--others", "--exclude-standard", `${dir}/src`], {
    cwd: ROOT,
    encoding: "utf8",
  });
  return listed.split("\0").filter(
    (file) => /\.tsx?$/.test(file) && !/\.d\.ts$|\.test\.tsx?$/.test(file) && existsSync(path.join(ROOT, file)),
  );
}

export function parse(file) {
  const text = readFileSync(path.join(ROOT, file), "utf8");
  return ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, file.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
}

const isT = (node) =>
  ts.isCallExpression(node) &&
  ((ts.isIdentifier(node.expression) && node.expression.text === "t") ||
    (ts.isPropertyAccessExpression(node.expression) && node.expression.name.text === "rich" && node.expression.expression.getText() === "t"));

const notShown = (node) =>
  (ts.isCallExpression(node) && /^console\./.test(node.expression.getText())) ||
  (ts.isNewExpression(node) && /^"缺少 [<A-Z]/.test(node.arguments?.[0]?.getText() ?? "")) ||
  (ts.isVariableDeclaration(node) && node.name.getText() === "metadata") ||
  (ts.isJsxAttribute(node) && node.name.getText() === "tokenSeparators");

const COMPARES = new Set([
  K.EqualsEqualsEqualsToken,
  K.ExclamationEqualsEqualsToken,
  K.GreaterThanEqualsToken,
  K.LessThanEqualsToken,
]);

const compared = (node) => ts.isBinaryExpression(node.parent) && COMPARES.has(node.parent.operatorToken.kind);

const named = (node) =>
  (ts.isPropertyAssignment(node.parent) && node.parent.name === node) ||
  ts.isLiteralTypeNode(node.parent) ||
  ts.isExternalModuleReference(node.parent) ||
  ts.isImportDeclaration(node.parent) ||
  ts.isExportDeclaration(node.parent);

export function shown(file, visit) {
  const walk = (node) => {
    if (ts.isTypeNode(node) || notShown(node)) return;
    if (ts.isPropertyAssignment(node) && /[一-鿿]/.test(node.name.getText())) visit(node.name, node.name.getText());
    const text =
      ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node) || ts.isJsxText(node)
        ? node.text
        : ts.isTemplateExpression(node)
          ? [node.head.text, ...node.templateSpans.map((span) => span.literal.text)].join("")
          : "";
    if (CHINESE.test(text) && !named(node) && !compared(node)) visit(node, text);
    ts.forEachChild(node, walk);
  };
  walk(file);
}

const lineOf = (file, node) => file.getLineAndCharacterOfPosition(node.getStart()).line + 1;

const nameOf = (property) => (property.name && (ts.isIdentifier(property.name) || ts.isStringLiteral(property.name)) ? property.name.text : "");

function asked(file, where) {
  const phrases = [];
  const wrong = [];
  const walk = (node) => {
    if (isT(node)) {
      const [key, values] = node.arguments;
      const at = `${where}:${lineOf(file, node)}`;
      if (!key || !ts.isStringLiteral(key) || !KEY.test(key.text)) {
        wrong.push(`${at} t() 的第一个参数要直接写 key（模块.意思）`);
      } else {
        const known = values && ts.isObjectLiteralExpression(values) && !values.properties.some(ts.isSpreadAssignment);
        const slots = known ? values.properties.map(nameOf) : [];
        phrases.push({ key: key.text, slots, counted: slots.includes("count"), where: at });
      }
    }
    ts.forEachChild(node, walk);
  };
  walk(file);
  return { phrases, wrong };
}

export function extract({ name, dir }) {
  const out = { name, dir, phrases: [], wrong: [] };
  for (const where of sources(dir)) {
    const file = parse(where);
    const { phrases, wrong } = asked(file, where);
    out.phrases.push(...phrases);
    out.wrong.push(...wrong);
    shown(file, (node, text) => {
      out.wrong.push(`${where}:${lineOf(file, node)} 中文要放进词条文件，这里写 t(key)：${text.trim().slice(0, 40)}`);
    });
  }
  return out;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.stdout.write(JSON.stringify(packages().map(extract)));
}
