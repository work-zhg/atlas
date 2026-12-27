import type { AppCreate } from "@atlas/api-types/usercenter";

import type { Field } from "./FieldsDrawer";

export const appFields = (platform = false): Field<AppCreate>[] => [
  { name: "name", label: "应用名称", required: true },
  {
    name: "code",
    label: "应用编码",
    placeholder: "例如：contract",
    disabled: platform,
    tooltip: platform ? "平台自带的应用，编码不能改" : undefined,
    pattern: { value: /^[a-z][a-z0-9-]{1,31}$/, message: "应为 2–32 位小写字母、数字或 -，以字母开头" },
  },
  { name: "home_url", label: "入口地址", placeholder: "https://", tooltip: "留空时，应用切换菜单中不显示该应用" },
  { name: "icon", label: "图标", placeholder: "输入一个 emoji" },
  { name: "description", label: "描述", textarea: true },
];
