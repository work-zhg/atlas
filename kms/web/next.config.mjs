import { siteConfig } from "@atlas/site/next.mjs";

export default siteConfig({
  packages: ["@atlas/appconfig-ui"],
  // 本地直接转给 KMS：它要的身份头得自己带（线上由网关写）
  proxy: {
    "/kms": process.env.KMS_API_ORIGIN ?? "http://127.0.0.1:8110",
  },
});
