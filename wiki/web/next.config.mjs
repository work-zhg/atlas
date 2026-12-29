import { siteConfig } from "@atlas/site/next.mjs";

export default siteConfig({
  packages: ["@atlas/shell-ui"],
  proxy: { "/wiki": process.env.WIKI_API_ORIGIN ?? "http://127.0.0.1:8180" },
});
