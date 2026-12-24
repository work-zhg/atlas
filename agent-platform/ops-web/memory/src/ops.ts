import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "memory",
  title: "记忆服务运营",
  nav: [
    { href: "/scopes", icon: "brain", label: "记忆作用域" },
    { href: "/params", icon: "sliders", label: "系统参数" },
  ],
};
