import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "usercenter",
  title: "用户中心运营",
  nav: [
    { href: "/apps", icon: "grid", label: "应用目录" },
    { href: "/params", icon: "sliders", label: "系统参数" },
  ],
};
