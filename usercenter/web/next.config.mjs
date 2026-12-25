import { siteConfig } from "@atlas/site/next.mjs";

const UC = process.env.UC_API_ORIGIN ?? "http://127.0.0.1:8030";

export default siteConfig({
  // 自助注册的接口在运营中心
  proxy: {
    "/api": `${UC}/api`,
    "/uc": UC,
    "/opscenter": process.env.OPS_API_ORIGIN ?? "http://127.0.0.1:8100",
  },
});
