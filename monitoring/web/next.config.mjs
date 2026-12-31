import { siteConfig } from "@atlas/site/next.mjs";

export default siteConfig({
  packages: ["@atlas/shell-ui", "@atlas/views-ui"],
  proxy: { "/monitoring": process.env.MONITORING_API_ORIGIN ?? "http://127.0.0.1:8150" },
});
