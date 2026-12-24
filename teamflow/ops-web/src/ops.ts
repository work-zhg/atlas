import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "teamflow",
  title: "AI TeamFlow 运营",
  nav: [
    { href: "/params", icon: "sliders", label: "系统参数" },
    { href: "/jobs", icon: "timer", label: "系统任务" },
  ],
};
