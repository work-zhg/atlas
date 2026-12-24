import path from "node:path";

import type { NextConfig } from "next";

// ★ 部署时经 API 网关：页面 /report-ui/…（basePath），接口 /report/v1/…（网关验 JWT、写身份头，
//   c4-model/report/container.html）。运营接口 /ops/v1 不在网关上，页面也用不到。
// ★ 本地开发：/report/… 经 Next 反向代理到报表服务（默认 :8130）；身份头要自己带（或经本地网关）。
const API_ORIGIN = process.env.REPORT_API_ORIGIN ?? "http://127.0.0.1:8130";

// 部署在子路径下时构建时设置 NEXT_PUBLIC_BASE_PATH；本地开发为空
const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

const config: NextConfig = {
  reactStrictMode: true,
  basePath: BASE_PATH || undefined,
  output: "standalone",
  // 产物追踪根 = 前端 workspace 根（仓库根）
  outputFileTracingRoot: path.join(__dirname, "../.."),
  transpilePackages: ["@atlas/ui", "@atlas/web-core", "@atlas/shell-ui", "antd", "@ant-design/icons", "rc-util", "rc-picker", "rc-tree", "rc-table"],
  async rewrites() {
    return BASE_PATH ? [] : [{ source: "/report/:path*", destination: `${API_ORIGIN}/:path*` }];
  },
};

export default config;
