import { cpSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const home = (name) => path.dirname(createRequire(import.meta.url).resolve(`${name}/package.json`));
const to = path.join(import.meta.dirname, "public/vendor");
const copy = (from, name) => cpSync(from, path.join(to, name), { recursive: true });

rmSync(to, { recursive: true, force: true });

const pdfjs = home("pdfjs-dist");
copy(path.join(pdfjs, "legacy/build/pdf.min.mjs"), "pdf.js");
copy(path.join(pdfjs, "legacy/build/pdf.worker.min.mjs"), "pdf.worker.js");
for (const name of ["cmaps", "standard_fonts", "wasm", "iccs"]) copy(path.join(pdfjs, name), name);

copy(path.join(home("mermaid"), "dist/mermaid.min.js"), "mermaid.js");
