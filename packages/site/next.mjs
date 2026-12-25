import path from "node:path";

import { PHASE_DEVELOPMENT_SERVER } from "next/constants.js";

/**
 * 站点的 Next 配置：export default siteConfig({ packages: ["@atlas/shell-ui"], proxy: { "/report": "http://127.0.0.1:8130" } })
 *
 * ★ 线上只有静态文件：next build 把每个页面生成好，放进 out/，由一个 Nginx 发出去（docker/pages/）。
 *   所以页面里没有服务端的东西：没有接口、中间件、cookies()；带编号的地址见 src/dynamic.tsx。
 * ★ 线上接口经 API 网关，和页面同源。本地没有网关，由 next dev 按 proxy 转过去。
 *
 * @param {object} [options]
 * @param {string[]} [options.packages] 用到的共享包（它们是源码，要一起编译）；ui、web-core、site 不用写
 * @param {Record<string, string>} [options.proxy] 本地开发时：地址前缀 → 转到哪
 * @returns {(phase: string) => import("next").NextConfig}
 */
export function siteConfig({ packages = [], proxy = {} } = {}) {
  return (phase) => {
    const developing = phase === PHASE_DEVELOPMENT_SERVER;
    return {
      reactStrictMode: true,
      // 线上每个站点在自己的前缀下（deploy/images.yaml），本地开发在根路径
      basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,
      // 共享包和依赖都在站点目录之外。不写的话 Next 会往上找锁文件，可能一路找到用户目录
      outputFileTracingRoot: path.join(import.meta.dirname, "../.."),
      transpilePackages: [
        "@atlas/site", "@atlas/ui", "@atlas/web-core", ...packages,
        // antd 的 ESM 产物要经 Next 编译，否则会和 CJS 混用报错
        "antd", "@ant-design/icons", "rc-util", "rc-picker", "rc-tree", "rc-table",
      ],
      // 本地开发不能用 export：它只认构建时列出来的编号
      ...(developing
        ? {
            rewrites: async () =>
              Object.entries(proxy).map(([prefix, target]) => (
                { source: `${prefix}/:path*`, destination: `${target}/:path*`, basePath: false }
              )),
          }
        : { output: "export" }),
    };
  };
}
