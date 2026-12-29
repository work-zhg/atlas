import path from "node:path";

import { PHASE_DEVELOPMENT_SERVER, PHASE_PRODUCTION_BUILD } from "next/constants.js";

import { writeWords } from "./words.mjs";

/**
 * @param {object} [options]
 * @param {string[]} [options.packages]
 * @param {Record<string, string>} [options.proxy]
 * @returns {(phase: string) => import("next").NextConfig}
 */
export function siteConfig({ packages = [], proxy = {} } = {}) {
  return (phase) => {
    const developing = phase === PHASE_DEVELOPMENT_SERVER;
    const shared = ["@atlas/site", "@atlas/ui", "@atlas/web-core", ...packages];
    if (developing || phase === PHASE_PRODUCTION_BUILD) writeWords(process.cwd(), shared);
    return {
      reactStrictMode: true,
      typescript: { ignoreBuildErrors: true },
      basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,
      outputFileTracingRoot: path.join(import.meta.dirname, "../.."),
      transpilePackages: [
        ...shared,
        "antd", "@ant-design/icons", "rc-util", "rc-picker", "rc-tree", "rc-table",
      ],
      ...(developing
        ? {
            rewrites: async () =>
              Object.entries(proxy).map(([prefix, target]) => (
                { source: `${prefix}/:path*`, destination: `${target}/:path*`, basePath: false }
              )),
          }
        : { output: "export" }),
    };
  };
}
