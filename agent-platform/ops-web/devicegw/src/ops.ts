import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "devicegw",
  title: "设备网关运营",
  nav: [
    { href: "/params", icon: "sliders", label: "系统参数" },
  ],
};
