import path from "node:path";

import type { NextConfig } from "next";

// ★ 部署时经 API 网关：页面 /kms-ui/…（basePath），管理接口 /kms/v1/…（网关验 JWT、写身份头，
//   c4-model/kms/container.html）。加解密接口不在网关上，页面里也没有任何「解密看原文」的入口。
// ★ 本地开发：/kms/… 经 Next 反向代理到 KMS 服务（默认 :8110）；身份头要自己带（或经本地网关）。
const API_ORIGIN = process.env.KMS_API_ORIGIN ?? "http://127.0.0.1:8110";

// 部署在子路径下时构建时设置 NEXT_PUBLIC_BASE_PATH；本地开发为空
const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

const config: NextConfig = {
  reactStrictMode: true,
  basePath: BASE_PATH || undefined,
  output: "standalone",
  // 产物追踪根 = 前端 workspace 根（仓库根）
  outputFileTracingRoot: path.join(__dirname, "../.."),
  transpilePackages: ["@atlas/ui", "@atlas/web-core", "@atlas/appconfig-ui", "antd", "@ant-design/icons", "rc-util", "rc-picker", "rc-tree", "rc-table"],
  async rewrites() {
    return BASE_PATH ? [] : [{ source: "/kms/:path*", destination: `${API_ORIGIN}/:path*` }];
  },
};

export default config;
