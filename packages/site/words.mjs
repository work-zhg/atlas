import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

const PACKAGES = path.join(import.meta.dirname, "..");
const WORDS = "src/locales/en-US.json";

/** @param {string} app @param {string[]} packages */
export function collectWords(app, packages) {
  const at = Object.fromEntries(packages.map((name) => [name, path.join(PACKAGES, name.replace("@atlas/", ""))]));
  return Object.fromEntries(
    Object.entries({ app, ...at })
      .map(([name, dir]) => /** @type {const} */ ([name, path.join(dir, WORDS)]))
      .filter(([, file]) => existsSync(file))
      .map(([name, file]) => [name, JSON.parse(readFileSync(file, "utf8"))]),
  );
}

/** @param {string} app @param {string[]} packages */
export function writeWords(app, packages) {
  const target = path.join(app, "public/locales");
  mkdirSync(target, { recursive: true });
  writeFileSync(path.join(target, "en-US.json"), JSON.stringify(collectWords(app, packages)));
}
