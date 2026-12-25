import { siteConfig } from "@atlas/site/next.mjs";

export default siteConfig({
  packages: ["@atlas/appconfig-ui"],
  proxy: {
    "/kms": process.env.KMS_API_ORIGIN ?? "http://127.0.0.1:8110",
  },
});
