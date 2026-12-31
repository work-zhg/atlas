import { siteConfig } from "@atlas/site/next.mjs";

export default siteConfig({
  packages: ["@atlas/shell-ui", "@atlas/views-ui"],
  proxy: { "/report": process.env.REPORT_API_ORIGIN ?? "http://127.0.0.1:8130" },
});
