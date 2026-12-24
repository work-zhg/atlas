import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "monitoring",
  title: "监控告警",
  nav: [
    { href: "/alerts", icon: "alert", label: "告警" },
    { href: "/configs", icon: "gauge", label: "告警配置" },
    { href: "/channels", icon: "send", label: "通知渠道" },
    { href: "/params", icon: "sliders", label: "系统参数" },
    { href: "/jobs", icon: "timer", label: "系统任务" },
  ],
};
