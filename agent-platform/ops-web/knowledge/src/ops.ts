import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "knowledge",
  title: "知识库运营",
  nav: [
    { href: "/capacity", icon: "gauge", label: "份额与容量" },
    { href: "/params", icon: "sliders", label: "系统参数" },
    { href: "/jobs", icon: "timer", label: "系统任务" },
  ],
};
