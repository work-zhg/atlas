import { siteConfig } from "@atlas/site/next.mjs";

export default siteConfig({
  packages: ["@atlas/shell-ui"],
  proxy: {
    "/coderepo": process.env.CODEREPO_API_ORIGIN ?? "http://127.0.0.1:8120",
  },
});
