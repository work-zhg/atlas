import { siteConfig } from "@atlas/site/next.mjs";

/**
 * 运营应用的 Next 配置：export default opsNextConfig()
 *
 * 接口都走运营服务：线上是 /opscenter（deploy/images.yaml），本地开发把 /api 转给它（默认 :8100）。
 *
 * @param {string[]} [extra] 这个应用另外用到的共享包
 */
export function opsNextConfig(extra = []) {
  return siteConfig({
    packages: ["@atlas/ops-ui", "@atlas/appconfig-ui", "@atlas/jobs-ui", ...extra],
    proxy: { "/api": `${process.env.OPS_API_ORIGIN ?? "http://127.0.0.1:8100"}/api` },
  });
}
