import path from "node:path";

import type { NextConfig } from "next";

// ★ 本地开发与后端同源：/api 经 Next 反向代理到 TeamFlow 后端（默认 :8040），/atlas 转给 Agent 平台
//   （节点对话组件直连它）。部署时这两条都由 API 网关转，不经这里。
const API_ORIGIN = process.env.TF_API_ORIGIN ?? "http://127.0.0.1:8040";
const ATLAS_ORIGIN = process.env.TF_ATLAS_ORIGIN ?? "http://127.0.0.1:8000";

// 部署在网关子路径下时（如 /uc、/teamflow）构建时设置 NEXT_PUBLIC_BASE_PATH；本地开发为空
const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

const config: NextConfig = {
  reactStrictMode: true,
  basePath: BASE_PATH || undefined,
  // 容器镜像只带 .next/standalone（自带最小 node_modules 与 server.js）
  output: "standalone",
  // 产物追踪根 = 前端 workspace 根（仓库根）：共享包 packages/chat-ui 与依赖都在 teamflow/web 之外
  outputFileTracingRoot: path.join(__dirname, "../.."),
  transpilePackages: ["@atlas/ui", "@atlas/web-core", "@atlas/shell-ui", "@atlas/chat-ui", "@atlas/jobs-ui", "antd", "@ant-design/icons", "rc-util", "rc-picker", "rc-tree", "rc-table"],
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_ORIGIN}/api/:path*` },
      { source: "/atlas/:path*", destination: `${ATLAS_ORIGIN}/:path*`, basePath: false },
    ];
  },
};

export default config;
