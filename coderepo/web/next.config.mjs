import { siteConfig } from "@atlas/site/next.mjs";

export default siteConfig({
  packages: ["@atlas/shell-ui"],
  // 本地直接转给代码仓库服务：它要的身份头得自己带（线上由网关写）
  proxy: {
    "/coderepo": process.env.CODEREPO_API_ORIGIN ?? "http://127.0.0.1:8120",
  },
});
