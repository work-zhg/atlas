import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "skill",
  title: "技能运营",
  nav: [
    { href: "/market", icon: "store", label: "技能市场" },
    { href: "/params", icon: "sliders", label: "系统参数" },
  ],
};
