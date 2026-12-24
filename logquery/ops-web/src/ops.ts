import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "logquery",
  title: "日志查询",
  nav: [
    { href: "/search", icon: "search", label: "查日志" },
    { href: "/records", icon: "history", label: "查询记录" },
    { href: "/params", icon: "sliders", label: "系统参数" },
    { href: "/jobs", icon: "timer", label: "系统任务" },
  ],
};
