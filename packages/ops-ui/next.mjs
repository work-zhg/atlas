import path from "node:path";

/**
 * 运营应用的 Next 配置：export default opsNextConfig()
 *
 * ★ 线上页面在 /<系统>-ops-ui，接口都走运营服务 /opscenter（deploy/images.yaml）。
 *   本地开发两个都不设：页面在根路径，/api 由 Next 转给运营服务（默认 :8100）。
 *
 * @param {string[]} [extra] 这个应用另外用到的共享包
 * @returns {import("next").NextConfig}
 */
export function opsNextConfig(extra = []) {
  const api = process.env.OPS_API_ORIGIN ?? "http://127.0.0.1:8100";
  return {
    reactStrictMode: true,
    basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,
    output: "standalone",
    // 产物追踪根 = 仓库根：共享包和依赖都在应用目录之外
    outputFileTracingRoot: path.join(import.meta.dirname, "../.."),
    transpilePackages: [
      "@atlas/ops-ui", "@atlas/ui", "@atlas/web-core", "@atlas/appconfig-ui", "@atlas/jobs-ui", ...extra,
      "antd", "@ant-design/icons", "rc-util", "rc-picker", "rc-tree", "rc-table",
    ],
    async rewrites() {
      return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
    },
  };
}
