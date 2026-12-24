import type { OpsApp } from "@atlas/ops-ui";

export const app: OpsApp = {
  system: "dataplatform",
  title: "数据平台运营",
  nav: [
    { href: "/runs", icon: "calendar", label: "批次" },
    { href: "/backfills", icon: "history", label: "补数据" },
    { href: "/tables", icon: "layers", label: "表与业务库" },
    { href: "/alerts", icon: "alert", label: "告警" },
    { href: "/params", icon: "sliders", label: "系统参数" },
    { href: "/jobs", icon: "timer", label: "系统任务" },
  ],
};
