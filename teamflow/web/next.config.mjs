import { siteConfig } from "@atlas/site/next.mjs";

export default siteConfig({
  packages: ["@atlas/shell-ui", "@atlas/chat-ui", "@atlas/jobs-ui"],
  // 节点里的对话组件直接调 Agent 平台
  proxy: {
    "/api": `${process.env.TF_API_ORIGIN ?? "http://127.0.0.1:8040"}/api`,
    "/atlas": process.env.TF_ATLAS_ORIGIN ?? "http://127.0.0.1:8000",
  },
});
