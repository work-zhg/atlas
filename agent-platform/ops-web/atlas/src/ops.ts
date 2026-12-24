import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "atlas",
  title: "Atlas 运营",
  nav: [
    { href: "/capacity", icon: "gauge", label: "份额与容量" },
    { href: "/templates", icon: "pkg", label: "沙箱模板" },
    { href: "/setup", icon: "spark", label: "新企业初始化" },
    { href: "/params", icon: "sliders", label: "系统参数" },
    { href: "/jobs", icon: "timer", label: "系统任务" },
  ],
};
