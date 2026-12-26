import { siteConfig } from "@atlas/site/next.mjs";

export function opsNextConfig(extra = []) {
  return siteConfig({
    packages: ["@atlas/ops-ui", "@atlas/shell-ui", "@atlas/appconfig-ui", "@atlas/jobs-ui", ...extra],
    proxy: { "/api": `${process.env.OPS_API_ORIGIN ?? "http://127.0.0.1:8100"}/api` },
  });
}
