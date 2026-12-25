import { siteConfig } from "@atlas/site/next.mjs";

export default siteConfig({
  packages: ["@atlas/shell-ui"],
  proxy: { "/message": process.env.MESSAGE_API_ORIGIN ?? "http://127.0.0.1:8170" },
});
