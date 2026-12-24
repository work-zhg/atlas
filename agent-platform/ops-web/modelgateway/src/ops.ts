import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "modelgateway",
  title: "模型平台运营",
  nav: [
    { href: "/market", icon: "layers", label: "模型市场" },
    { href: "/tenants", icon: "building", label: "企业添加的模型" },
    { href: "/param-styles", icon: "plug", label: "参数写法" },
    { href: "/params", icon: "sliders", label: "系统参数" },
    { href: "/jobs", icon: "timer", label: "系统任务" },
  ],
};
