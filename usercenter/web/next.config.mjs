import { siteConfig } from "@atlas/site/next.mjs";

const UC = process.env.UC_API_ORIGIN ?? "http://127.0.0.1:8030";

export default siteConfig({
  proxy: {
    "/api": `${UC}/api`,
    "/uc": UC,
    "/opscenter": process.env.OPS_API_ORIGIN ?? "http://127.0.0.1:8100",
  },
});
